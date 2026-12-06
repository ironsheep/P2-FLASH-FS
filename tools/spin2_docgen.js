#!/usr/bin/env node
//
// spin2_docgen.js - generate the .txt documentation page of a Spin2 source with the Spin2 VS Code
// extension's own "Generate Documentation" command, from the command line.
//
// The command lives in the extension's client bundle and reads the active editor. This script
// loads that bundle with a stand-in for the VS Code API, registers the extension's commands, hands
// the command each file as if it were open in the editor, and lets it write <file>.txt beside the
// source, exactly as the command does in VS Code. The language server is not started: the command
// does not use it.
//
// Usage: node tools/spin2_docgen.js FILE.spin2 ...
//   writes FILE.txt next to each FILE.spin2 and prints one line per file
//
// The extension: the newest ironsheepproductionsllc.spin2-* folder under
// ~/.vscode-server/extensions or ~/.vscode/extensions, or the folder named by SPIN2_EXTENSION_DIR.
// After an extension update, regenerate a page from a commit whose page and source were made
// together and compare it with the committed page before trusting the output.
//
// Exit: 0 every page written; 2 usage, a missing extension, a bundle this script does not
//       recognise, or a page not written.

'use strict';
const Module = require('module');
const fs = require('fs');
const os = require('os');
const path = require('path');

const COMMAND = 'spinExtension.generate.documentation.file';
// activate() creates the language client and then registers the commands; only the commands are needed.
// The minifier renames these functions in every build, so they are matched by shape: the client is
// made in "try{<client>=<make>(n),<register>(n)," just before the call that locates the tools.
const CLIENT_START = /try\{\w+=\w+\(n\),(\w+\(n\),)(?=\w+\(\)\.catch\(e=>\{\w+\(`\* locateTools)/g;

function fail(message) {
    console.error('spin2_docgen: ' + message);
    process.exit(2);
}

function findExtension() {
    if (process.env.SPIN2_EXTENSION_DIR) return process.env.SPIN2_EXTENSION_DIR;
    const found = [];
    for (const base of [path.join(os.homedir(), '.vscode-server', 'extensions'), path.join(os.homedir(), '.vscode', 'extensions')]) {
        if (!fs.existsSync(base)) continue;
        for (const name of fs.readdirSync(base)) {
            if (name.startsWith('ironsheepproductionsllc.spin2-')) found.push(path.join(base, name));
        }
    }
    found.sort((a, b) => path.basename(a).localeCompare(path.basename(b), undefined, { numeric: true }));
    return found.length ? found[found.length - 1] : null;
}

// A value that accepts any property read, call or construction, for the parts of the API the
// command never uses.
function stub(name) {
    const f = function () { return stub(name + '()'); };
    return new Proxy(f, {
        get(t, p) {
            if (p === 'then') return undefined;
            if (p === Symbol.toPrimitive) return () => '';
            if (p === Symbol.iterator) return function* () {};
            if (p === 'length') return 0;
            return stub(name + '.' + String(p));
        },
        apply() { return stub(name + '()'); },
        construct() { return stub('new ' + name); },
    });
}

// The editor the command reads: one document, replaced for each file.
const EndOfLine = { LF: 1, CRLF: 2 };
const editor = { document: null };

function openInEditor(file) {
    const text = fs.readFileSync(file, 'utf8');
    const lines = text.split(/\r?\n/);
    if (lines.length && lines[lines.length - 1] === '') lines.pop();
    editor.document = {
        eol: text.includes('\r\n') ? EndOfLine.CRLF : EndOfLine.LF,
        uri: { fsPath: file },
        fileName: file,
        lineCount: lines.length,
        lineAt: (i) => ({ text: lines[i] }),
        getText: () => text,
        languageId: 'spin2',
    };
}

function main() {
    const files = process.argv.slice(2);
    if (!files.length || files.some((f) => !f.endsWith('.spin2'))) fail('usage: node tools/spin2_docgen.js FILE.spin2 ...');
    for (const f of files) if (!fs.existsSync(f)) fail('no such file: ' + f);
    const extensionDir = findExtension();
    if (!extensionDir) fail('the Spin2 extension was not found; set SPIN2_EXTENSION_DIR');
    const bundlePath = path.join(extensionDir, 'client', 'out', 'extension.js');
    const bundleText = fs.readFileSync(bundlePath, 'utf8');
    if ((bundleText.match(CLIENT_START) || []).length !== 1) fail('the extension bundle is not laid out as this script expects (' + path.basename(extensionDir) + ')');

    const commands = new Map();
    const config = { get: (k, d) => d, has: () => false, inspect: () => undefined, update: async () => {} };
    const vscode = {
        EndOfLine,
        commands: { registerCommand: (id, cb) => { commands.set(id, cb); return { dispose() {} }; }, executeCommand: async () => {} },
        window: new Proxy({ visibleTextEditors: [editor] }, {
            get(t, p) { return p === 'activeTextEditor' ? editor : p in t ? t[p] : stub('window.' + String(p)); },
        }),
        workspace: new Proxy({ getConfiguration: () => config, workspaceFolders: [] }, {
            get(t, p) { return p in t ? t[p] : stub('workspace.' + String(p)); },
        }),
    };
    // The bundle copies the module's own properties when it loads, so every name it may read must exist then.
    for (const m of bundleText.matchAll(/\.([A-Za-z_]\w*)/g)) {
        if (!(m[1] in vscode)) vscode[m[1]] = stub('vscode.' + m[1]);
    }
    const load = Module._load;
    Module._load = function (request) {
        if (request === 'vscode') return vscode;
        return load.apply(this, arguments);
    };

    openInEditor(path.resolve(files[0]));   // the bundle reads the active editor while it loads
    const extModule = new Module(bundlePath, module);
    extModule.filename = bundlePath;
    extModule.paths = Module._nodeModulePaths(path.dirname(bundlePath));
    extModule._compile(bundleText.replace(CLIENT_START, 'try{$1'), bundlePath);
    const context = new Proxy({ subscriptions: [], extensionPath: extensionDir, asAbsolutePath: (p) => path.join(extensionDir, p) }, {
        get(t, p) { return p in t ? t[p] : stub('context.' + String(p)); },
    });
    return Promise.resolve()
        .then(() => extModule.exports.activate(context))
        .catch(() => {})
        .then(async () => {
            const generate = commands.get(COMMAND);
            if (!generate) fail('the extension did not register ' + COMMAND);
            for (const f of files) {
                const file = path.resolve(f);
                const page = file.replace(/\.spin2$/, '.txt');
                const before = fs.existsSync(page) ? fs.statSync(page).mtimeMs : -1;
                openInEditor(file);
                await generate();
                if (!fs.existsSync(page) || fs.statSync(page).mtimeMs === before) fail('no page written for ' + f);
                console.log('wrote  ' + path.relative(process.cwd(), page));
            }
            setTimeout(() => process.exit(0), 100);
        });
}

main();

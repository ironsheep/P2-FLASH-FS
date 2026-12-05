#!/usr/bin/env node
//
// spin2_format.js - format Spin2 source with the formatter of the Spin2 VS Code extension,
// from the command line, with this project's settings.
//
// The formatter lives in the extension's language server. This script starts that server,
// opens each file in it, asks for the document to be formatted, and applies the answer. It
// formats exactly as "Format Document" does in VS Code when the same settings are in force.
//
// Usage: node tools/spin2_format.js [--check] FILE.spin2 ...
//   (no option)  rewrite each file that the formatter changes; print one line per file
//   --check      change nothing; exit 1 when a file is not as the formatter leaves it
//
// Settings: every setting of the extension at its default (read from the extension's
// package.json), then the values in tools/spin2_format.settings.json over them. That file is
// the project's record of how its source is formatted; put the same values in VS Code's settings
// to format the same way by hand.
//
// The extension: the newest ironsheepproductionsllc.spin2-* folder under
// ~/.vscode-server/extensions or ~/.vscode/extensions, or the folder named by SPIN2_EXTENSION_DIR.
//
// Exit: 0 done (with --check: every file is formatted); 1 --check found a file to format;
//       2 usage, a missing extension, or the server failed.

'use strict';
const cp = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');

const SETTLE_MS = 3000;          // the server parses a document it has just been given before it formats it
const REPLY_LIMIT_MS = 120000;   // a file's format request that has no answer by then is a failure

function fail(message) {
    console.error('spin2_format: ' + message);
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

// The settings as VS Code would hand them over: defaults first, the project's values over them,
// as one nested object ("a.b.c": v becomes {a: {b: {c: v}}}).
function loadSettings(extensionDir) {
    const manifest = JSON.parse(fs.readFileSync(path.join(extensionDir, 'package.json'), 'utf8'));
    const contributed = manifest.contributes.configuration;
    const properties = Array.isArray(contributed) ? Object.assign({}, ...contributed.map((part) => part.properties)) : contributed.properties;
    const flat = {};
    for (const key of Object.keys(properties)) {
        if (properties[key].default !== undefined) flat[key] = properties[key].default;
    }
    Object.assign(flat, JSON.parse(fs.readFileSync(path.join(__dirname, 'spin2_format.settings.json'), 'utf8')));
    const nested = {};
    for (const [key, value] of Object.entries(flat)) {
        const parts = key.split('.');
        let node = nested;
        for (let i = 0; i < parts.length - 1; i++) {
            if (typeof node[parts[i]] !== 'object' || node[parts[i]] === null) node[parts[i]] = {};
            node = node[parts[i]];
        }
        node[parts[parts.length - 1]] = value;
    }
    return nested;
}

function settingAt(settings, section) {
    if (!section) return settings;
    let node = settings;
    for (const part of section.split('.')) {
        if (node === null || node === undefined) return null;
        node = node[part];
    }
    return node === undefined ? null : node;
}

// Apply the server's text edits, last one first so that earlier offsets stay true.
function applyEdits(text, edits) {
    const lines = text.split('\n');
    const lineStart = [0];
    for (let i = 0; i < lines.length; i++) lineStart.push(lineStart[i] + lines[i].length + 1);
    const offsetOf = (position) => Math.min(lineStart[Math.min(position.line, lines.length)] + position.character, text.length);
    const ordered = edits.slice().sort((a, b) => offsetOf(b.range.start) - offsetOf(a.range.start));
    let result = text;
    for (const edit of ordered) {
        result = result.slice(0, offsetOf(edit.range.start)) + edit.newText + result.slice(offsetOf(edit.range.end));
    }
    return result;
}

async function main() {
    const args = process.argv.slice(2);
    const checkOnly = args[0] === '--check';
    const files = checkOnly ? args.slice(1) : args;
    if (files.length === 0 || files.some((name) => name.startsWith('--'))) fail('usage: node tools/spin2_format.js [--check] FILE.spin2 ...');
    const extensionDir = findExtension();
    if (!extensionDir) fail('the Spin2 extension was not found; set SPIN2_EXTENSION_DIR');
    const serverPath = path.join(extensionDir, 'server', 'out', 'server.js');
    if (!fs.existsSync(serverPath)) fail('no language server at ' + serverPath);
    const settings = loadSettings(extensionDir);

    const server = cp.spawn(process.execPath, [serverPath, '--stdio'], { stdio: ['pipe', 'pipe', 'ignore'] });
    server.on('exit', (code) => { if (code !== null && code !== 0) fail('the language server ended with code ' + code); });
    let received = Buffer.alloc(0);
    let nextId = 1;
    const waiting = new Map();
    const send = (message) => {
        const body = Buffer.from(JSON.stringify(Object.assign({ jsonrpc: '2.0' }, message)), 'utf8');
        server.stdin.write('Content-Length: ' + body.length + '\r\n\r\n');
        server.stdin.write(body);
    };
    const request = (method, params) => new Promise((resolve, reject) => {
        const id = nextId++;
        const timer = setTimeout(() => reject(new Error('no answer to ' + method)), REPLY_LIMIT_MS);
        waiting.set(id, (message) => { clearTimeout(timer); resolve(message); });
        send({ id, method, params });
    });
    server.stdout.on('data', (chunk) => {
        received = Buffer.concat([received, chunk]);
        for (;;) {
            const headerEnd = received.indexOf('\r\n\r\n');
            if (headerEnd < 0) return;
            const length = parseInt(/Content-Length: (\d+)/i.exec(received.slice(0, headerEnd).toString())[1], 10);
            if (received.length < headerEnd + 4 + length) return;
            const message = JSON.parse(received.slice(headerEnd + 4, headerEnd + 4 + length).toString('utf8'));
            received = received.slice(headerEnd + 4 + length);
            if (message.id !== undefined && message.method) {
                // a request from the server: its settings, or something this client has no answer for
                const result = message.method === 'workspace/configuration' ? message.params.items.map((item) => settingAt(settings, item.section)) : null;
                send({ id: message.id, result });
            } else if (message.id !== undefined && waiting.has(message.id)) {
                waiting.get(message.id)(message);
                waiting.delete(message.id);
            }
        }
    });

    const rootUri = 'file://' + path.resolve(path.join(__dirname, '..'));
    await request('initialize', {
        processId: process.pid,
        rootUri,
        workspaceFolders: [{ uri: rootUri, name: path.basename(rootUri) }],
        capabilities: { workspace: { configuration: true, workspaceFolders: true }, textDocument: { formatting: {} } },
    });
    send({ method: 'initialized', params: {} });
    send({ method: 'workspace/didChangeConfiguration', params: { settings } });

    let unformatted = 0;
    for (const file of files) {
        const text = fs.readFileSync(file, 'utf8');
        const uri = 'file://' + path.resolve(file);
        send({ method: 'textDocument/didOpen', params: { textDocument: { uri, languageId: 'spin2', version: 1, text } } });
        await new Promise((resolve) => setTimeout(resolve, SETTLE_MS));
        const answer = await request('textDocument/formatting', { textDocument: { uri }, options: { tabSize: 4, insertSpaces: true } });
        if (answer.error) fail(file + ': ' + answer.error.message);
        const formatted = applyEdits(text, answer.result || []);
        send({ method: 'textDocument/didClose', params: { textDocument: { uri } } });
        if (formatted === text) {
            console.log('unchanged  ' + file);
        } else if (checkOnly) {
            unformatted++;
            console.log('NOT FORMATTED  ' + file);
        } else {
            fs.writeFileSync(file, formatted);
            console.log('formatted  ' + file);
        }
    }
    server.kill();
    process.exit(checkOnly && unformatted > 0 ? 1 : 0);
}

main().catch((error) => fail(error.message));

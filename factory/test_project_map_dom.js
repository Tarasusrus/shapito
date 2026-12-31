// Run the shipped page scripts against real loopback HTTP and a minimal DOM.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const [launch, index, staged, trace, folder, modulePath, addedPath, warningPath] = process.argv.slice(2);
const tokens = JSON.parse(fs.readFileSync(0, 'utf8'));
const initialURL = new URL(launch);
const origin = initialURL.origin;
const secret = initialURL.hash.slice(1);
let location = new URL(launch);
const requests = [];
const nativeFetch = global.fetch;
const voidTags = new Set(['meta', 'link', 'input', 'img', 'br', 'hr']);

class Element {
    constructor(tag) {
        this.tagName = tag.toUpperCase();
        this.attributes = {};
        this.childNodes = [];
        this.dataset = {};
        this.hidden = false;
        this.classList = {
            add: (...names) => this.className = [...new Set([...this.classes, ...names])].join(' '),
            remove: (...names) => this.className = this.classes.filter(name => !names.includes(name)).join(' '),
            contains: name => this.classes.includes(name),
            toggle: (name, on = !this.classes.includes(name)) => {
                if (on) this.classList.add(name);
                else this.classList.remove(name);
                return on;
            },
        };
        this.listeners = {};
        this.style = {setProperty() {}};
        this.clientWidth = 1800;
        this.clientHeight = 1200;
        this.offsetHeight = 1200;
    }
    getBoundingClientRect() { return {left: 0, right: 0, top: 0, bottom: 0}; }
    get children() { return this.childNodes.filter(node => node instanceof Element); }
    get firstChild() { return this.childNodes[0] ?? null; }
    get classes() { return (this.className || '').split(/\s+/).filter(Boolean); }
    get textContent() { return this.childNodes.map(node => node.textContent ?? String(node)).join(''); }
    set textContent(text) { this.replaceChildren(String(text)); }
    set innerHTML(html) {
        assert.ok(!String(html).includes('data-map-sentinel'), 'Repository data was interpreted as HTML');
        assert.equal(html, '', 'DOM fixture supports innerHTML for clearing a container');
        this.replaceChildren();
    }
    append(...nodes) { for (const node of nodes) this.appendChild(node); }
    appendChild(node) {
        if (node instanceof Element) node.parentNode = this;
        this.childNodes.push(node);
        return node;
    }
    replaceChildren(...nodes) { this.childNodes = []; this.append(...nodes); }
    setAttribute(name, value) {
        this.attributes[name] = String(value);
        if (name === 'class') this.className = String(value);
        if (name === 'id') this.id = String(value);
        if (name === 'disabled' || name === 'hidden') this[name] = true;
    }
    getAttribute(name) { return this.attributes[name] ?? null; }
    addEventListener(event, handler) { (this.listeners[event] ??= []).push(handler); }
    descendants() { return this.children.flatMap(child => [child, ...child.descendants()]); }
    querySelectorAll(selector) {
        return this.descendants().filter(node => selector[0] === '#' ? node.id === selector.slice(1)
            : selector[0] === '.' ? node.classes.includes(selector.slice(1))
                : node.tagName === selector.toUpperCase());
    }
    querySelector(selector) { return this.querySelectorAll(selector)[0] ?? null; }
    click() {
        if (this.disabled) return;
        const event = {target: this, currentTarget: this, preventDefault() {}};
        this.onclick?.(event);
        for (const handler of this.listeners.click ?? []) handler(event);
    }
}

const document = new Element('document');
const stack = [document];
for (const [type, name, attrs] of tokens) {
    if (type === 'text') stack.at(-1).append(name);
    if (type === 'start') {
        const node = new Element(name);
        for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value ?? '');
        stack.at(-1).append(node);
        if (!voidTags.has(name)) stack.push(node);
    }
    if (type === 'end' && stack.at(-1).tagName === name.toUpperCase()) stack.pop();
}
document.body = document.querySelector('body') ?? document;
document.getElementById = id => document.querySelector(`#${id}`);
document.createElement = name => new Element(name);
document.createElementNS = (_namespace, name) => new Element(name);
document.createTextNode = text => String(text);
const visible = node => !(node.hidden || node.getAttribute('aria-hidden') === 'true') &&
    (!node.parentNode || visible(node.parentNode));
const controls = () => document.descendants().filter(node => visible(node) &&
    (node.tagName === 'BUTTON' || node.getAttribute('role') === 'button' || node.tagName === 'A'));
const shown = () => document.descendants().filter(visible)
    .flatMap(node => node.childNodes.filter(child => typeof child === 'string')).join('\n');
const control = predicate => {
    const match = controls().find(node => predicate(node.textContent.trim()));
    assert.ok(match, 'Expected visible control was missing');
    return match;
};
const refresh = () => control(text => text === 'Обновить');
const gitTrace = () => fs.readFileSync(trace, 'utf8');

const context = vm.createContext({document, URL, Headers, console, setTimeout, clearTimeout,
    get location() { return location; },
    history: {replaceState(_state, _title, value) { location = new URL(value, location); }},
    localStorage: undefined, sessionStorage: undefined,
    async fetch(path, options) {
        assert.equal(location.href, `${origin}${initialURL.pathname}`);
        const url = new URL(path, location);
        assert.equal(url.origin, origin);
        assert.equal(url.hash, '');
        assert.ok(!url.href.includes(secret));
        const headers = new Headers(options?.headers);
        assert.equal(headers.get('Authorization'), `Bearer ${secret}`);
        assert.equal(headers.has('Origin'), false);
        if (options?.method === 'POST') headers.set('Origin', origin);
        const response = await nativeFetch(url, {...options, headers});
        requests.push([options?.method ?? 'GET', url.pathname, response.status]);
        return response;
    },
});
context.window = context;
context.addEventListener = () => {};

async function until(predicate, description) {
    for (let attempt = 0; attempt < 100; attempt++) {
        if (predicate()) return;
        await new Promise(resolve => setTimeout(resolve, 20));
    }
    assert.fail(description);
}

function assertPrivateDOM() {
    assert.ok(!document.textContent.includes(secret));
    for (const node of document.descendants()) {
        assert.equal(node.getAttribute('data-map-sentinel'), null);
        assert.ok(Object.values(node.attributes).every(value => !value.includes(secret)));
    }
    assert.ok(!document.querySelector('input'), 'Repository markup created an input');
}

(async () => {
    for (const link of document.querySelectorAll('link')) {
        if (link.getAttribute('rel') !== 'stylesheet') continue;
        const url = new URL(link.getAttribute('href'), origin);
        assert.equal(url.origin, origin);
        const response = await nativeFetch(url);
        assert.equal(response.status, 200);
        assert.match(response.headers.get('Content-Type'), /text\/css/);
        await response.text();
    }
    const scripts = document.querySelectorAll('script');
    assert.ok(scripts.length);
    for (const script of scripts) {
        const url = new URL(script.getAttribute('src'), origin);
        assert.equal(url.origin, origin);
        const response = await nativeFetch(url);
        assert.equal(response.status, 200);
        vm.runInContext(await response.text(), context, {filename: url.pathname});
    }
    await until(() => requests.length && !refresh().disabled, 'Initial refresh did not complete');
    assert.deepEqual(requests, [['POST', '/api/refresh', 200]]);
    assert.ok(shown().includes(folder), 'Initial map did not render the literal folder name');
    const initial = shown();
    assert.ok(!shown().includes('other folder 719'));
    assertPrivateDOM();

    refresh().click();
    await until(() => requests.length === 2 && !refresh().disabled, 'Refresh did not complete');
    assert.deepEqual(requests[1], ['POST', '/api/refresh', 200]);
    const collected = gitTrace();
    control(text => text.includes(folder)).click();
    await until(() => shown().includes(modulePath.split('/').at(-1)), 'Folder did not display its module');
    assertPrivateDOM();
    const file = modulePath.split('/').at(-1);
    assert.ok(document.querySelector('.center').textContent.includes(modulePath), 'The file is not in the middle of its links');
    control(text => text === 'Ход работы').click();
    assert.match(shown(), /Записанных работ над этим проектом нет/);
    control(text => text === 'Проект').click();
    control(text => text.includes(file)).click();
    assert.ok(document.querySelector('.center').textContent.includes(modulePath), 'A card does not open its file');
    control(text => /назад|к карте|все папки/i.test(text)).click();
    assert.ok(shown().includes(folder));
    assert.equal(requests.length, 2, 'Navigation should reuse the snapshot');
    assert.equal(gitTrace(), collected, 'Navigation should not access Git');

    fs.writeFileSync(index, 'corrupt fixture index');
    refresh().click();
    await until(() => requests.length === 3 && !refresh().disabled, 'Failed refresh did not complete');
    assert.equal(requests.at(-1)[2], 503);
    assert.match(shown(), /Git/);
    assert.match(shown(), /устарел/i);
    assert.ok(shown().includes(folder), 'Refresh failure discarded the previous map');
    assert.ok(!shown().includes('other folder 719'));

    fs.copyFileSync(staged, index);
    refresh().click();
    await until(() => requests.length === 4 && !refresh().disabled, 'Retry did not complete');
    assert.equal(requests.at(-1)[2], 200);
    assert.doesNotMatch(shown(), /устарел/i);
    control(text => text.includes(addedPath.split('/')[0])).click();
    await until(() => shown().includes(addedPath.split('/').at(-1)), 'New block did not show its module');
    assert.equal(requests.length, 4);
    assertPrivateDOM();
    assert.ok(initial.includes(warningPath), 'Missing source warning did not name the file');
    assert.match(initial, /неполн/i);
})().catch(error => { console.error(error); process.exitCode = 1; });

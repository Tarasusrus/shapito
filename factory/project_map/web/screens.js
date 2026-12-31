'use strict';
// Three screens over one snapshot: the project, a file with its links, the recorded works.
// Names from the repository reach the page only as text, never as markup.

const PALETTE = ['#e8953a', '#b07cf0', '#2fb8a6', '#e0608f', '#5b9cf5', '#58b868', '#4fb3d9', '#b9b648'];
const GREY = '#8b95a1';
const LANGUAGES = {go: ['Go', 'Go', '#6fd3ea'], python: ['Py', 'Python', '#f5d060'], shell: ['sh', 'Shell', '#a9dc8c']};
const FOREIGN = new Set(['vendor', 'third_party', 'third-party', 'node_modules']);
const STAGES = {read: 'не прочитан', parse: 'не разобран', worker: 'сбой разбора', resolve: 'связи не определены'};
const WIDTH = 1800;
const CARDS = 30;
const LINES = 14;
// How many cards a frame shows: a big folder of other people's code gives its place to the project.
const shownCards = frame => frame.files.length <= CARDS + 1 ? frame.files.length : frame.foreign ? 6 : CARDS + 1;

const AUTHOR = '#e8953a', TESTER = '#b07cf0', CODER = '#5b9cf5', JUDGE = '#58b868';
const ROLES = {
    'scout': ['Разведчик', AUTHOR], 'architect': ['Архитектор', AUTHOR], 'planner': ['Автор плана', AUTHOR],
    'author-goal': ['Автор цели', AUTHOR], 'author-spec': ['Автор требований', AUTHOR],
    'author-stories': ['Автор частей', AUTHOR], 'author-design': ['Автор замысла', AUTHOR],
    'author-tasks': ['Автор задач', AUTHOR], 'tester': ['Тестировщик', TESTER],
    'tester-old': ['Тестировщик, старые тесты', TESTER], 'coder': ['Программист', CODER],
    'coder-codex': ['Программист', CODER], 'acceptor': ['Приёмщик', JUDGE], 'acceptor-claude': ['Приёмщик', JUDGE],
    'acceptor-spec': ['Проверка требований', JUDGE], 'acceptor-design': ['Проверка замысла', JUDGE],
};
const CHECKS = {'check-first': 'До начала', 'check-plan': 'План'};
const OUTCOMES = {'asks': 'задал вопрос', 'refused': 'отказ', 'refused-result': 'результат отклонён', 'broke': 'сбой',
    'old-tests': 'спорит со старым тестом', 'stopped': 'остановлен', 'lost': 'прерван', 'no-end': 'нет итога',
    'check-failed': 'не прошли'};
const BEGINS = /^(check-first|author|coder|planner|architect|scout|tester-old)/;

function element(tag, props = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(props)) {
        if (key === 'color') node.style.setProperty('--c', value);
        else if (key === 'click') { node.type = 'button'; node.addEventListener('click', value); }
        else if (key === 'text') node.textContent = value;
        else if (key === 'class') node.className = value;
        else node.setAttribute(key, value);
    }
    node.append(...children.filter(child => child != null));
    return node;
}

function shape(tag, attributes, text) {
    const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
    if (text !== undefined) node.textContent = text;
    return node;
}

function plural(count, one, few, many) {
    const tens = count % 100, units = count % 10;
    const word = units === 1 && tens !== 11 ? one : units > 1 && units < 5 && (tens < 10 || tens > 20) ? few : many;
    return `${count} ${word}`;
}
const filesText = count => plural(count, 'файл', 'файла', 'файлов');
const linesText = count => plural(count, 'строка', 'строки', 'строк');
const total = (items, value) => items.reduce((sum, item) => sum + (value(item) || 0), 0);

function duration(seconds) {
    if (seconds == null) return '—';
    const whole = Math.round(seconds);
    if (whole < 60) return `${whole} с`;
    if (whole < 3600) return `${Math.floor(whole / 60)} мин ${whole % 60} с`;
    return `${Math.floor(whole / 3600)} ч ${Math.floor(whole % 3600 / 60)} мин`;
}
function tokens(count) {
    if (count >= 1e6) return `${(count / 1e6).toFixed(1).replace('.', ',')} млн`;
    return count >= 1e3 ? `${Math.round(count / 1e3)} тыс.` : String(count);
}

// ---- the model: outer frames are top folders, inner frames are their folders ----

function buildModel(snapshot) {
    const files = new Map(), frames = new Map(), outers = [];
    for (const folder of snapshot.folders) {
        const outer = {key: folder.folderKey, label: folder.label, frames: []};
        outers.push(outer);
        for (const module of folder.modules) {
            const parts = module.relativePath.split('/');
            const inner = parts.length > 2 ? parts[1] : '';
            const key = `${folder.folderKey}/${inner}`;
            if (!frames.has(key)) {
                const label = inner ? `${folder.label}/${inner}` : folder.label;
                const frame = {key, label, own: !inner, outer, files: [], foreign: label.split('/').some(part => FOREIGN.has(part))};
                frames.set(key, frame);
                outer.frames.push(frame);
            }
            const file = {path: module.relativePath, name: parts.at(-1), language: module.language, frame: frames.get(key),
                below: parts.length > 3 ? parts.at(-2) : '', lines: snapshot.lines[module.relativePath], uses: [], users: []};
            files.set(file.path, file);
            file.frame.files.push(file);
        }
    }
    for (const {source, target} of snapshot.links) {
        const from = files.get(source), to = files.get(target);
        if (from && to) { from.uses.push(to); to.users.push(from); }
    }
    let color = 0;
    for (const outer of outers) {
        // Own files first, then the big folders, other people's code last.
        outer.frames.sort((a, b) => a.foreign - b.foreign || b.own - a.own
            || b.files.length - a.files.length || (a.label < b.label ? -1 : 1));
        for (const frame of outer.frames) {
            frame.color = frame.foreign ? GREY : PALETTE[color++ % PALETTE.length];
            frame.files.sort((a, b) => b.users.length - a.users.length || (b.lines || 0) - (a.lines || 0)
                || (a.path < b.path ? -1 : 1));
        }
    }
    return {files, frames, outers};
}

// Links between frames of one outer frame, or between two outer frames as a whole.
function frameLinks(model) {
    const found = new Map();
    for (const file of model.files.values()) {
        for (const target of file.uses) {
            let from = file.frame, to = target.frame;
            if (from === to) continue;
            if (from.outer !== to.outer) { from = from.outer; to = to.outer; }
            const key = `${from.key}>${to.key}>${file.language}`;
            if (!found.has(key)) found.set(key, {from, to, language: file.language, count: 0});
            found.get(key).count++;
        }
    }
    const links = [...found.values()].sort((a, b) => b.count - a.count);
    links.forEach((link, index) => { link.weak = index >= LINES; });
    return links;
}

// ---- where the frames stand ----

function packRows(frames, columns) {
    const rows = [];
    let free = 0;
    for (const frame of frames) {
        frame.columns = Math.min(columns, Math.max(1, Math.ceil(shownCards(frame) / 6)));
        if (frame.columns > free) { rows.push([]); free = columns; }
        rows.at(-1).push(frame);
        free -= frame.columns;
    }
    for (const row of rows) {
        // A row takes the whole width, the fullest frames get the rest first.
        for (let rest = columns - total(row, frame => frame.columns); rest > 0; rest--) {
            row.reduce((a, b) => shownCards(b) / b.columns > shownCards(a) / a.columns ? b : a).columns++;
        }
    }
    return rows;
}
const rowHeight = row => Math.max(...row.map(frame => Math.ceil(shownCards(frame) / frame.columns)));

function placeOuters(outers) {
    if (outers.length === 1) {
        outers[0].rows = packRows(outers[0].frames, 8);
        return [outers];
    }
    const sides = [{columns: 5, height: 0, outers: []}, {columns: 3, height: 0, outers: []}];
    const size = outer => total(outer.frames, frame => shownCards(frame) + 3);
    for (const outer of [...outers].sort((a, b) => size(b) - size(a))) {
        const side = sides[0].height <= sides[1].height ? sides[0] : sides[1];
        outer.rows = packRows(outer.frames, side.columns);
        side.outers.push(outer);
        side.height += total(outer.rows, row => rowHeight(row) + 1.5);
    }
    return sides.map(side => side.outers);
}

// ---- lines ----

function boxOf(node, stage) {
    const box = node.getBoundingClientRect(), zero = stage.getBoundingClientRect();
    return {left: box.left - zero.left, right: box.right - zero.left, top: box.top - zero.top, bottom: box.bottom - zero.top};
}

class Wires {
    constructor(stage) {
        this.stage = stage;
        this.svg = shape('svg', {class: 'wires', width: 1, height: 1, 'aria-hidden': 'true'});
        this.pills = [];
        this.defs = shape('defs', {});
        this.colors = new Set();
        this.svg.append(this.defs);
    }
    line(points, color, {label, at, arrow = true, group} = {}) {
        if (arrow && !this.colors.has(color)) {
            this.colors.add(color);
            const marker = shape('marker', {id: `arrow-${color.slice(1)}`, viewBox: '0 0 10 10', refX: 9, refY: 5,
                markerWidth: 5, markerHeight: 5, orient: 'auto'});
            marker.append(shape('path', {d: 'M0 0L10 5L0 10z', fill: color}));
            this.defs.append(marker);
        }
        const parent = group || this.svg;
        const wire = shape('polyline', {points: points.map(point => point.join()).join(' '), stroke: color});
        if (arrow) wire.setAttribute('marker-end', `url(#arrow-${color.slice(1)})`);
        parent.append(wire);
        if (label) {
            const width = label.length * 8 + 14;
            parent.append(shape('rect', {x: at[0] - width / 2, y: at[1] - 10, width, height: 20, rx: 6, stroke: color}),
                shape('text', {x: at[0], y: at[1] + 4.5}, label));
        }
    }
    done() { this.stage.append(this.svg); }
}

// Every line runs in free space only: between rows, along the inner right side, or between the two columns.
function planLinks(links) {
    const channels = new Map(), lanes = new Map();
    const take = (map, key, link) => {
        if (!map.has(key)) map.set(key, {strong: 0, weak: 0});
        const use = map.get(key);
        // Weak lines appear one frame at a time, so they share a track.
        return link.weak ? (use.weak = 1, -1) : use.strong++;
    };
    for (const link of links) {
        const {from, to} = link;
        if (!from.outer) {
            link.kind = 'between';
            link.lane = take(lanes, 'middle', link);
            continue;
        }
        const down = to.row > from.row, key = row => `${from.outer.key}:${row}`;
        if (from.row === to.row && Math.abs(from.index - to.index) === 1) {
            link.kind = 'beside';
        } else if (from.row === to.row) {
            link.kind = 'under';
            link.channels = [[key(from.row), take(channels, key(from.row), link)]];
        } else {
            const first = down ? from.row : from.row - 1, last = down ? to.row - 1 : to.row;
            link.kind = 'across';
            link.channels = [[key(first), take(channels, key(first), link)]];
            if (first !== last) {
                link.channels.push([key(last), take(channels, key(last), link)]);
                link.lane = take(lanes, from.outer.key, link);
            }
        }
    }
    const width = use => use ? 22 * use.strong + 12 * use.weak : 0;
    return {channelGap: key => channels.has(key) ? 20 + width(channels.get(key)) : 0,
        laneGap: key => lanes.has(key) ? 10 + width(lanes.get(key)) : 0,
        track: (map, key, index) => 14 + 22 * (index < 0 ? (map === 'lane' ? lanes : channels).get(key).strong : index)};
}

function drawLinks(links, plan, stage, wires) {
    const boxes = new Map(), box = thing => {
        if (!boxes.has(thing)) boxes.set(thing, boxOf(thing.node, stage));
        return boxes.get(thing);
    };
    const ports = new Map();
    const port = (frame, side, link) => {
        const key = `${frame.key}|${side}`;
        if (!ports.has(key)) ports.set(key, []);
        ports.get(key).push(link);
    };
    for (const link of links) {
        if (link.kind === 'between' || link.kind === 'beside') continue;
        const up = link.kind === 'across' && link.to.row < link.from.row;
        link.sides = [up ? 'top' : 'bottom', link.kind === 'under' || up ? 'bottom' : 'top'];
        port(link.from, link.sides[0], link);
        port(link.to, link.sides[1], link);
    }
    const middle = frame => (box(frame).left + box(frame).right) / 2;
    const portX = (frame, side, link) => {
        const all = ports.get(`${frame.key}|${side}`), place = box(frame);
        const other = item => middle(item.from === frame ? item.to : item.from);
        const order = [...all].sort((a, b) => other(a) - other(b));
        return place.left + (order.indexOf(link) + 1) * (place.right - place.left) / (all.length + 1);
    };
    const alone = (frame, side) => ports.get(`${frame.key}|${side}`).length === 1;
    const inside = (x, frame) => x > box(frame).left + 16 && x < box(frame).right - 16;
    const besides = new Map();
    let middleSide = 0;
    for (const link of links) {
        const {from, to} = link, a = box(from), b = box(to), color = LANGUAGES[link.language][2];
        const group = shape('g', {class: link.weak ? 'link weak' : 'link'});
        link.node = group;
        wires.svg.append(group);
        const text = String(link.count);
        if (link.kind === 'beside') {
            const key = [from.key, to.key].sort().join();
            const y = a.top + 22 + 24 * (besides.get(key) || 0);
            besides.set(key, (besides.get(key) || 0) + 1);
            const right = to.index > from.index, start = right ? a.right : a.left, end = right ? b.left : b.right;
            wires.line([[start, y], [end, y]], color, {label: text, at: [(start + end) / 2 - (right ? 4 : -4), y], group});
        } else if (link.kind === 'between') {
            const gutter = box({node: stage.querySelector('.gutter')});
            const x = gutter.left + plan.track('lane', 'middle', link.lane);
            const y = 60 + 26 * (middleSide++ % 8);
            const height = place => Math.min(place.top + y, place.bottom - 12);
            const side = place => place.right <= gutter.left + 1 ? place.right : place.left;
            wires.line([[side(a), height(a)], [x, height(a)], [x, height(b)], [side(b), height(b)]], color,
                {label: text, at: [x, (height(a) + height(b)) / 2], group});
        } else {
            let start = portX(from, link.sides[0], link), end = portX(to, link.sides[1], link);
            if (link.kind === 'across' && link.lane === undefined) {
                if (alone(to, link.sides[1]) && inside(start, to)) end = start;
                else if (alone(from, link.sides[0]) && inside(end, from)) start = end;
            }
            const levels = link.channels.map(([key, index]) => {
                const channel = [...stage.querySelectorAll('.channel')].find(node => node.channelKey === key);
                return boxOf(channel, stage).top + plan.track('channel', key, index);
            });
            const points = [[start, a[link.sides[0]]], [start, levels[0]]];
            let at = [(start + end) / 2, levels[0]];
            if (link.lane !== undefined) {
                const x = boxOf(from.outer.lane, stage).left + plan.track('lane', from.outer.key, link.lane);
                points.push([x, levels[0]], [x, levels[1]]);
                at = [x, (levels[0] + levels[1]) / 2];
            }
            points.push([end, levels.at(-1)], [end, b[link.sides[1]]]);
            wires.line(points, color, {label: text, at, group});
        }
    }
}

// ---- the screens ----

function createScreens() {
    const map = document.getElementById('map');
    const tabs = document.getElementById('screens');
    const zoom = document.getElementById('zoom');
    const state = {screen: 'project', file: null, work: null};
    let model, snapshot, stage, scale = 1, position = [0, 0], dragged = false;

    const names = {project: 'Проект', file: 'Файл и связи', work: 'Ход работы'};
    const buttons = Object.entries(names).map(([key, text]) => {
        const button = element('button', {text, click: () => go({screen: key})});
        button.screen = key;
        return button;
    });
    tabs.append(...buttons);
    zoom.append(element('button', {text: '+', 'aria-label': 'Крупнее', click: () => zoomBy(1.25)}),
        element('button', {text: '−', 'aria-label': 'Мельче', click: () => zoomBy(0.8)}),
        element('button', {text: 'Целиком', click: fit}));

    function go(change) {
        Object.assign(state, change);
        draw();
        fit();
    }

    function card(file) {
        const [mark] = LANGUAGES[file.language];
        const facts = [file.users.length ? `нужен ${file.users.length}` : '', file.lines == null ? '' : `${file.lines} стр.`, file.below];
        const button = element('button', {class: 'card', color: file.frame.color, title: file.path,
            click: () => go({screen: 'file', file: file.path})},
        element('i', {class: `mark ${file.language}`, text: mark}),
        element('span', {}, element('strong', {text: file.name}), element('small', {text: facts.filter(Boolean).join(' · ')})));
        if (state.screen === 'file' && state.file === file.path) button.setAttribute('aria-current', 'true');
        return button;
    }

    function openFolder(frame) {
        go({screen: 'file', file: frame.files[0].path});
    }

    function folderFrame(frame, columns, limit) {
        const shown = frame.files.length > limit ? frame.files.slice(0, limit - 1) : frame.files;
        const cards = element('div', {class: 'cards'}, ...shown.map(card));
        cards.style.setProperty('--n', columns);
        if (shown.length < frame.files.length) {
            cards.append(element('button', {class: 'card more', color: frame.color,
                text: `ещё ${filesText(frame.files.length - shown.length)}`, click: () => openFolder(frame)}));
        }
        const lines = total(frame.files, file => file.lines);
        return element('section', {class: 'frame', color: frame.color},
            element('h3', {}, element('button', {class: 'title', text: frame.own && frame.outer.frames.length > 1 ? `${frame.label}, свои файлы` : frame.label, click: () => openFolder(frame)}),
                element('span', {text: `${filesText(frame.files.length)}, ${linesText(lines)}`})), cards);
    }

    function legend(rows) {
        return element('div', {class: 'legend'}, ...rows.map(row => element('div', {}, ...row)));
    }
    const swatch = (color, className = 'swatch') => element('i', {class: className, color});

    function warnings() {
        if (snapshot.complete) return null;
        const list = snapshot.issues.slice(0, 6).map(issue =>
            element('li', {text: `${issue.path} (${STAGES[issue.stage] || issue.stage})`}));
        if (snapshot.issues.length > 6) list.push(element('li', {text: `и ещё ${snapshot.issues.length - 6}`}));
        return element('section', {class: 'frame warning', color: '#e5534b'}, element('h3', {text: 'Анализ неполный'}),
            element('p', {text: 'Файлы, которые не удалось прочитать или полностью разобрать.'}), element('ul', {}, ...list));
    }

    function drawProject() {
        const columns = placeOuters(model.outers);
        for (const outer of model.outers) {
            outer.rows.forEach((row, index) => row.forEach((frame, place) => { frame.row = index; frame.index = place; }));
        }
        const links = frameLinks(model), plan = planLinks(links);
        const languages = [...new Set([...model.files.values()].map(file => file.language))].sort();
        const linked = languages.filter(language => links.some(link => link.language === language));
        const marks = languages.flatMap(language => [element('i', {class: `mark ${language}`, text: LANGUAGES[language][0]}),
            element('span', {text: LANGUAGES[language][1]})]);
        const hidden = links.filter(link => link.weak).length;
        const root = element('div', {class: 'root'}, element('strong', {text: snapshot.project}),
            element('span', {text: `${filesText(model.files.size)} кода, тестовых файлов ${snapshot.testCount}`}));
        const top = element('div', {class: 'top'}, legend([marks,
            ...linked.map(language => [swatch(LANGUAGES[language][2], 'dash'),
                element('span', {text: `импорты ${LANGUAGES[language][1]}, число на линии: сколько их`})]),
            [element('span', {text: '«нужен 5»: файл импортируют пять других'})],
            ...(hidden ? [[element('span', {text: `Видны самые сильные связи, ещё ${hidden} появятся при наведении на рамку`})]] : [])]),
        root, warnings() || element('div'));
        const sides = columns.map(outers => element('div', {class: 'column'}, ...outers.map(outer => {
            if (outer.frames.length === 1) {
                const frame = outer.frames[0];
                frame.node = outer.node = folderFrame(frame, frame.columns, shownCards(frame));
                return outer.node;
            }
            const inner = element('div', {class: 'rows'});
            outer.rows.forEach((row, index) => {
                const line = element('div', {class: 'row'}, ...row.map(frame => {
                    frame.node = folderFrame(frame, frame.columns, shownCards(frame));
                    frame.node.style.setProperty('--w', frame.columns);
                    return frame.node;
                }));
                const channel = element('div', {class: 'channel'}), gap = plan.channelGap(`${outer.key}:${index}`);
                channel.channelKey = `${outer.key}:${index}`;
                channel.style.height = `${Math.max(gap, index < outer.rows.length - 1 ? 20 : 0)}px`;
                inner.append(line, channel);
            });
            outer.lane = element('div', {class: 'lane'});
            outer.lane.style.width = `${plan.laneGap(outer.key)}px`;
            outer.node = element('section', {class: 'frame outer'}, element('h3', {}, element('b', {text: outer.label}),
                element('span', {text: filesText(total(outer.frames, frame => frame.files.length))})),
            element('div', {class: 'body'}, inner, outer.lane));
            return outer.node;
        })));
        const gutter = element('div', {class: 'gutter'});
        gutter.style.width = `${Math.max(24, plan.laneGap('middle') + 8)}px`;
        const body = element('div', {class: 'columns'}, sides[0], ...(sides.length > 1 ? [gutter, sides[1]] : []));
        stage.replaceChildren(top, model.files.size ? body : element('p', {class: 'empty', text: 'Исходники не найдены.'}));
        const wires = new Wires(stage);
        if (model.files.size) drawTree(root, columns, wires);
        drawLinks(links, plan, stage, wires);
        wires.done();
        const near = new Map();
        for (const link of links) {
            for (const {node} of [link.from, link.to]) near.set(node, (near.get(node) || new Set()).add(link));
        }
        // The innermost frame under the pointer that has links shows them.
        let lit;
        const light = event => {
            let node = event.type === 'mouseover' ? event.target : null;
            while (node && node !== stage && !near.has(node)) node = node.parentNode;
            const mine = near.get(node);
            if (mine === lit) return;
            lit = mine;
            wires.svg.classList.toggle('picked', Boolean(mine));
            for (const link of links) link.node.classList.toggle('on', Boolean(mine) && mine.has(link));
        };
        stage.addEventListener('mouseover', light);
        stage.addEventListener('mouseleave', light);
    }

    function drawTree(root, columns, wires) {
        const from = boxOf(root, stage), x = (from.left + from.right) / 2, color = '#68717d';
        const turn = Math.min(...columns.map(outers => boxOf(outers[0].node, stage).top)) - 28;
        columns.forEach((outers, side) => outers.forEach((outer, index) => {
            const to = boxOf(outer.node, stage), middle = (to.left + to.right) / 2;
            if (!index) {
                wires.line([[x, from.bottom], [x, turn], [middle, turn], [middle, to.top]], color, {arrow: false});
                return;
            }
            const edge = side ? to.right : to.left, lane = edge + (side ? 14 : -14), y = to.top + 22;
            wires.line([[middle, turn], [lane, turn], [lane, y], [edge, y]], color, {arrow: false});
        }));
    }

    function drawFile() {
        let file = model.files.get(state.file);
        if (!file) file = [...model.files.values()].sort((a, b) =>
            Math.min(b.users.length, b.uses.length) - Math.min(a.users.length, a.uses.length))[0];
        if (!file) {
            stage.replaceChildren(element('p', {class: 'empty', text: 'Исходники не найдены.'}));
            return;
        }
        state.file = file.path;
        const side = (items, title, none) => {
            const shown = items.slice(0, 40).map(card);
            const rest = items.length > 40 ? element('p', {text: `и ещё ${items.length - 40}`}) : null;
            return element('div', {class: 'side'}, element('h4', {text: `${title}: ${items.length}`}),
                items.length ? element('div', {class: 'cards'}, ...shown, rest) : element('p', {text: none}));
        };
        const users = side(file.users, 'Кому нужен', 'Никто не импортирует. Его могут запускать напрямую.');
        const uses = side(file.uses, 'Что использует', 'Файлов проекта не импортирует.');
        const facts = element('dl');
        for (const [name, value] of [['Язык', LANGUAGES[file.language][1]], ['Строк', file.lines ?? '—'],
            ['Нужен файлам', file.users.length], ['Сам использует', file.uses.length]]) {
            facts.append(element('dt', {text: name}), element('dd', {text: String(value)}));
        }
        const center = element('section', {class: 'frame center', color: file.frame.color}, element('h2', {text: file.name}),
            element('p', {text: file.path}), facts,
            file.language === 'shell' ? element('p', {text: 'Связи скриптов Shell карта не ищет.'}) : null);
        stage.replaceChildren(element('div', {class: 'focus'}, folderFrame(file.frame, 2, Infinity),
            element('section', {class: 'frame outer'}, element('h3', {}, element('b', {text: 'Связи файла'}),
                element('span', {text: 'нажатие на соседа делает главным его'}),
                element('button', {class: 'back', text: 'К карте', click: () => go({screen: 'project'})})),
            element('div', {class: 'relations'}, users, center, uses))));
        const wires = new Wires(stage), middle = boxOf(center, stage), height = (middle.top + middle.bottom) / 2;
        const join = (nodes, items, incoming) => nodes.forEach((node, index) => {
            const place = boxOf(node, stage), y = (place.top + place.bottom) / 2, shift = index - (nodes.length - 1) / 2;
            const step = Math.min(18, (middle.bottom - middle.top - 24) / nodes.length);
            const end = height + shift * step, bend = Math.min(Math.abs(shift) * 9, 60);
            const source = incoming ? items[index] : file, color = LANGUAGES[source.language][2];
            if (incoming) {
                const x = (place.right + middle.left) / 2 + bend;
                wires.line([[place.right, y], [x, y], [x, end], [middle.left, end]], color);
            } else {
                const x = (middle.right + place.left) / 2 - bend;
                wires.line([[middle.right, end], [x, end], [x, y], [place.left, y]], color);
            }
        });
        join([...users.querySelectorAll('.card')], file.users, true);
        join([...uses.querySelectorAll('.card')], file.uses, false);
        wires.done();
    }

    function sessionCard(session) {
        const known = OUTCOMES[session.outcome];
        if (!session.agent) {
            const bad = session.outcome !== 'done';
            return element('div', {class: 'card check', color: bad ? '#e5534b' : '#68717d'}, element('span', {},
                element('strong', {text: CHECKS[session.role] || 'Тесты'}),
                element('small', {text: bad ? known || session.outcome : duration(session.seconds)})));
        }
        const [name, color] = ROLES[session.role] || [session.role, GREY];
        const facts = [duration(session.seconds), known || (session.input ? `${tokens(session.input)} ток.` : '')];
        return element('div', {class: known ? 'card stopped' : 'card', color, title: session.model}, element('span', {},
            element('strong', {text: name}), element('small', {text: facts.filter(Boolean).join(' · ')})));
    }

    function rounds(sessions) {
        const result = [[]];
        for (const session of sessions) {
            const now = result.at(-1);
            if (BEGINS.test(session.role) && now.some(item => item.role !== 'check-first')) result.push([]);
            result.at(-1).push(session);
        }
        return result;
    }

    function stepTitle(step) {
        const words = [step.part && `Часть ${step.part}`, step.task && `задача ${step.task}`].filter(Boolean).join(', ');
        return !words ? 'Начало работы' : words[0].toUpperCase() + words.slice(1);
    }

    function drawWork() {
        const works = snapshot.works;
        const work = works.find(item => item.name === state.work) || works[0];
        if (!work) {
            stage.replaceChildren(element('p', {class: 'empty',
                text: 'Записанных работ над этим проектом нет. Они появятся после команды shapito do.'}));
            return;
        }
        state.work = work.name;
        const agents = work.steps.flatMap(step => step.sessions).filter(session => session.agent);
        const spent = total(agents, session => session.seconds);
        const steps = work.steps.map(step => {
            const own = step.sessions.filter(session => session.agent), seconds = total(own, session => session.seconds);
            const judged = own.filter(session => /^acceptor/.test(session.role)).length;
            const list = rounds(step.sessions), wide = list.length > 8;
            const facts = [duration(seconds), spent ? `${Math.round(seconds / spent * 100)}% времени агентов` : '',
                judged ? `проверок вторым агентом: ${judged}` : ''];
            const grid = element('div', {class: 'rounds'}, ...list.map((round, index) => element('div', {class: 'round'},
                element('span', {class: 'number', text: `Шаг ${index + 1}`}), ...round.map(sessionCard))));
            grid.style.setProperty('--rows', wide ? Math.ceil(list.length / 2) : list.length);
            const node = element('section', {class: 'frame step', color: GREY}, element('h3', {}, element('b', {text: stepTitle(step)}),
                element('span', {text: facts.filter(Boolean).join(', ')})),
            step.task && step.say ? element('p', {text: step.say}) : null, grid);
            return {node, wide};
        });
        const rows = [];
        for (const step of steps) {
            const last = rows.at(-1);
            if (step.wide || !last || last[0].wide || last.length === 3) rows.push([step]);
            else last.push(step);
        }
        const number = (value, text) => element('div', {}, element('strong', {text: value}), element('span', {text}));
        const when = new Date(work.began * 1000).toLocaleString('ru-RU', {day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit'});
        const root = element('div', {class: 'root'}, element('strong', {text: `Работа ${work.name}`}), element('span', {text: when}));
        const top = element('div', {class: 'top'}, root, element('div', {class: 'numbers'},
            number(String(agents.length), 'запусков агентов'), number(duration(spent), 'агенты работали'),
            number(duration(work.elapsed), 'от начала до конца'),
            number(tokens(total(agents, item => item.input)), 'токенов прочитано'),
            number(tokens(total(agents, item => item.output)), 'токенов написано')),
        legend([[swatch(AUTHOR), element('span', {text: 'автор'}), swatch(TESTER), element('span', {text: 'тестировщик'})],
            [swatch(CODER), element('span', {text: 'программист'}), swatch(JUDGE), element('span', {text: 'проверяющий'})],
            [swatch('#68717d'), element('span', {text: 'проверка программой'}), swatch('#ffb4a8', 'swatch dashed'), element('span', {text: 'остановка'})]]));
        const choice = works.length > 1 ? element('div', {class: 'choice'}, element('span', {text: 'Работы:'}),
            ...works.map(item => {
                const button = element('button', {text: item.name, title: item.say, click: () => go({work: item.name})});
                button.setAttribute('aria-pressed', String(item === work));
                return button;
            })) : null;
        stage.replaceChildren(...[choice, top, work.say ? element('p', {class: 'say', text: work.say}) : null,
            element('div', {class: 'steps'}, ...rows.map(row => element('div', {class: 'row'}, ...row.map(step => step.node))))]
            .filter(Boolean));
        const wires = new Wires(stage), color = '#8b95a1';
        const places = steps.map(step => boxOf(step.node, stage));
        rows.forEach((row, index) => {
            const at = steps.indexOf(row[0]);
            row.slice(1).forEach((_, place) => wires.line([[places[at + place].right, places[at + place].top + 22],
                [places[at + place + 1].left, places[at + place].top + 22]], color));
            if (!index) return;
            const from = places[at - 1], to = places[at], x = from.left + 40, end = to.left + 40;
            const bottom = Math.max(...rows[index - 1].map(step => places[steps.indexOf(step)].bottom)), turn = (bottom + to.top) / 2;
            wires.line([[x, from.bottom], [x, turn], [end, turn], [end, to.top]], color);
        });
        wires.done();
    }

    // ---- moving about ----

    function put() { stage.style.transform = `translate(${position[0]}px,${position[1]}px) scale(${scale})`; }
    function fit() {
        const width = map.clientWidth / WIDTH, whole = Math.min(width, map.clientHeight / stage.offsetHeight);
        // A long page keeps readable cards and is scrolled instead.
        scale = Math.max(whole, Math.min(width, 0.6)) || 1;
        position = [Math.max(0, (map.clientWidth - WIDTH * scale) / 2), 0];
        put();
    }
    function zoomBy(factor, x = map.clientWidth / 2, y = map.clientHeight / 2) {
        const next = Math.min(4, Math.max(0.1, scale * factor));
        position = [x - (x - position[0]) * next / scale, y - (y - position[1]) * next / scale];
        scale = next;
        put();
    }
    let drag;
    map.addEventListener('pointerdown', event => {
        dragged = false;
        drag = event.button ? null : [event.clientX - position[0], event.clientY - position[1], event.clientX, event.clientY];
    });
    window.addEventListener('pointermove', event => {
        if (!drag) return;
        if (Math.hypot(event.clientX - drag[2], event.clientY - drag[3]) > 5) dragged = true;
        if (dragged) { position = [event.clientX - drag[0], event.clientY - drag[1]]; put(); }
    });
    for (const name of ['pointerup', 'pointercancel']) window.addEventListener(name, () => {
        drag = null;
        // The click that ends a drag comes before the timer.
        setTimeout(() => { dragged = false; });
    });
    map.addEventListener('click', event => {
        if (dragged) { event.stopPropagation(); event.preventDefault(); }
    }, true);
    map.addEventListener('wheel', event => {
        event.preventDefault();
        const box = map.getBoundingClientRect();
        if (event.ctrlKey || event.metaKey) zoomBy(Math.exp(-event.deltaY * 0.01), event.clientX - box.left, event.clientY - box.top);
        else { position = [position[0] - event.deltaX, position[1] - event.deltaY]; put(); }
    }, {passive: false});

    function draw() {
        for (const button of buttons) button.setAttribute('aria-pressed', String(button.screen === state.screen));
        stage = element('div', {class: 'stage'});
        map.replaceChildren(stage);
        ({project: drawProject, file: drawFile, work: drawWork})[state.screen]();
    }

    return {
        show(data) {
            const first = !snapshot;
            snapshot = data;
            model = buildModel(snapshot);
            draw();
            if (first) fit();
            else put();
        },
    };
}

function showReport(snapshot) {
    document.getElementById('refresh').hidden = true;
    document.getElementById('status').textContent = `Снимок ${snapshot.revision}`;
    createScreens().show(snapshot);
}

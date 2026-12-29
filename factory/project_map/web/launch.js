(() => {
    const credential = location.hash.slice(1);
    if (credential) {
        history.replaceState(null, '', location.pathname);
    }

    const button = document.getElementById('refresh');
    const status = document.getElementById('status');
    const map = document.getElementById('map');
    if (!credential) {
        status.textContent = 'Открой ссылку текущего запуска карты.';
        return;
    }

    function element(tag, text, className) {
        const node = document.createElement(tag);
        if (text !== undefined) node.textContent = text;
        if (className) node.className = className;
        return node;
    }

    function action(label, handler, className) {
        const control = element('button', label, className);
        control.type = 'button';
        control.addEventListener('click', handler);
        return control;
    }

    function renderFolders(folders) {
        const blocks = element('div', undefined, 'folder-grid');
        for (const folder of folders) {
            blocks.append(action(folder.label, () => {
                selectedFolder = folder.folderKey;
                renderSnapshot();
            }, 'folder'));
        }
        return folders.length ? blocks : element('p', 'Исходники не найдены.');
    }

    function renderModules(folder) {
        const list = element('ul', undefined, 'modules');
        for (const module of folder.modules) {
            list.append(element('li', `${module.relativePath} · ${module.language}`));
        }
        return list;
    }

    let snapshot;
    let selectedFolder;
    function renderSnapshot() {
        if (!map) return;
        const folder = snapshot.folders.find(item => item.folderKey === selectedFolder);
        const content = element('section', undefined, 'map-content');
        if (folder) {
            content.append(action('К карте', () => {
                selectedFolder = undefined;
                renderSnapshot();
            }));
            content.append(element('h2', folder.label), renderModules(folder));
        } else {
            selectedFolder = undefined;
            content.append(element('h2', 'Папки'), renderFolders(snapshot.folders));
        }
        const tests = element('section', undefined, 'tests');
        tests.append(element('h2', 'Тесты'), element('p', `Тестовых файлов: ${snapshot.testCount}`));
        map.replaceChildren(content, tests);
        if (!snapshot.complete) {
            const issueStages = {read: 'не прочитан', parse: 'не разобран',
                worker: 'сбой разбора', resolve: 'связи не определены'};
            const warnings = element('section');
            const list = element('ul');
            for (const issue of snapshot.issues) {
                list.append(element('li', `${issue.path} (${issueStages[issue.stage] || issue.stage})`));
            }
            warnings.append(element('h2', 'Анализ неполный'),
                element('p', 'Файлы, которые не удалось прочитать или полностью разобрать.'), list);
            map.append(warnings);
        }
    }

    async function refresh() {
        button.disabled = true;
        status.textContent = 'Загрузка данных карты…';
        try {
            const response = await fetch('/api/refresh', {
                method: 'POST',
                mode: 'same-origin',
                redirect: 'error',
                headers: {Authorization: `Bearer ${credential}`},
            });
            const data = await response.json();
            if (response.ok) {
                snapshot = data;
                renderSnapshot();
                status.textContent = 'Данные карты обновлены.';
            } else {
                showFailure(data.error);
            }
        } catch {
            showFailure('Не удалось обновить карту. Попробуй ещё раз.');
        } finally {
            button.disabled = false;
        }
    }

    function showFailure(message) {
        status.textContent = message + (snapshot ? ' Данные устарели.' : '');
    }

    button.addEventListener('click', refresh);
    refresh();
})();

(() => {
    const credential = location.hash.slice(1);
    if (credential) {
        history.replaceState(null, '', location.pathname);
    }

    const button = document.getElementById('refresh');
    const status = document.getElementById('status');
    if (!credential) {
        status.textContent = 'Открой ссылку текущего запуска карты.';
        return;
    }
    const screens = createScreens();
    let loaded = false;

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
                screens.show(data);
                loaded = true;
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
        status.textContent = message + (loaded ? ' Данные устарели.' : '');
    }

    button.addEventListener('click', refresh);
    refresh();
})();

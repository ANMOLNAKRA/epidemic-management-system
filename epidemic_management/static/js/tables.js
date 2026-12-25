for (const search of document.querySelectorAll('[data-filter]')) {
  const table = document.getElementById(search.dataset.filter);
  const emptyState = document.getElementById(search.dataset.filter + '-empty');
  search.addEventListener('input', () => {
    const term = search.value.trim().toLowerCase();
    let visible = 0;
    for (const row of table.tBodies[0].rows) {
      row.hidden = !Array.from(row.cells).some(cell => cell.textContent.toLowerCase().includes(term));
      visible += Number(!row.hidden);
    }
    emptyState.hidden = visible !== 0;
  });
}

for (const form of document.querySelectorAll('[data-confirm]')) {
  form.addEventListener('submit', event => {
    if (!window.confirm(form.dataset.confirm)) event.preventDefault();
  });
}

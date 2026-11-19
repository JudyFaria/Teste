// Controle de oferta de turmas e demanda (tela 11, RF-48 a RF-55).
import { api } from '../api.js';
import { h, alertBox, confirmDialog, fieldErrors, toast, DAY_LABEL } from '../ui.js';

const DAYS = ['SEG', 'TER', 'QUA', 'QUI', 'SEX', 'SAB'];

export async function renderAdmin(root) {
  const [terms, disciplines] = await Promise.all([api.admin.terms(), api.admin.disciplines()]);
  // começa no período mais recente que já tem turmas
  let term = terms[0];
  for (const t of terms) {
    if ((await api.admin.departments(t)).length) { term = t; break; }
  }
  let tab = 'oferta';
  let editing = null; // null | {} (nova) | turma

  const message = h('div');
  const body = h('div');
  const tabs = h('div', { class: 'tabs' });

  root.replaceChildren(
    h('div', { class: 'page-head' }, h('h1', {}, 'Controle de oferta de turmas')),
    tabs, message, body);

  function drawTabs() {
    tabs.replaceChildren(
      h('button', { class: `btn ${tab === 'oferta' ? 'active' : ''}`, onclick: () => { tab = 'oferta'; draw(); } }, 'Turmas'),
      h('button', { class: `btn ${tab === 'demanda' ? 'active' : ''}`, onclick: () => { tab = 'demanda'; draw(); } }, 'Demanda (matrículas)'));
  }

  function termSelect(onchange) {
    return h('select', { 'aria-label': 'Período letivo', onchange: (e) => { term = e.target.value; onchange(); } },
      terms.map((t) => h('option', { value: t, selected: t === term }, `Período ${t}`)));
  }

  async function draw() {
    drawTabs();
    message.replaceChildren();
    if (tab === 'oferta') await drawOffer();
    else await drawDemand();
  }

  // ------------------------------------------------------------- turmas
  // Filtros mantidos ao trocar de aba/período.
  const filters = { query: '', depts: [], day: '' };
  const PAGE = 100;

  // Paginação numerada: ‹ 1 … 4 5 6 … 20 ›
  function pager(total, page, go) {
    const pages = Math.ceil(total / PAGE);
    if (pages <= 1) return null;
    const nums = [...new Set([1, page - 1, page, page + 1, pages])].filter((n) => n >= 1 && n <= pages).sort((a, b) => a - b);
    const items = [];
    nums.forEach((n, i) => {
      if (i && n - nums[i - 1] > 1) items.push(h('span', { class: 'pager-gap' }, '…'));
      items.push(h('button', {
        class: `btn small ${n === page ? 'active' : ''}`, type: 'button',
        'aria-current': n === page ? 'page' : null, onclick: () => go(n),
      }, String(n)));
    });
    return h('nav', { class: 'pager', 'aria-label': 'Paginação' },
      h('button', { class: 'btn small', type: 'button', disabled: page === 1, onclick: () => go(page - 1), 'aria-label': 'Página anterior' }, '‹ Anterior'),
      ...items,
      h('button', { class: 'btn small', type: 'button', disabled: page === pages, onclick: () => go(page + 1), 'aria-label': 'Próxima página' }, 'Próxima ›'));
  }
  const pageRange = (total, page) => {
    const from = (page - 1) * PAGE;
    return [from, Math.min(from + PAGE, total)];
  };

  function deptPicker(departments, onchange) {
    const summary = h('summary', { class: 'btn' });
    const label = () => {
      summary.textContent = filters.depts.length
        ? `Departamentos: ${filters.depts.join(', ')}`
        : 'Todos os departamentos';
    };
    const boxes = departments.map((d) => h('label', { class: 'check' },
      h('input', {
        type: 'checkbox', value: d.code, checked: filters.depts.includes(d.code),
        onchange: () => {
          filters.depts = boxes.map((b) => b.querySelector('input')).filter((i) => i.checked).map((i) => i.value);
          label(); onchange();
        },
      }),
      ` ${d.code} `, h('span', { class: 'muted' }, `(${d.sections})`)));
    const clear = h('button', {
      class: 'btn link small', type: 'button',
      onclick: () => { boxes.forEach((b) => { b.querySelector('input').checked = false; }); filters.depts = []; label(); onchange(); },
    }, 'Limpar');
    label();
    return h('details', { class: 'dept-picker' }, summary,
      h('div', { class: 'dept-menu' }, clear, h('div', { class: 'dept-grid' }, boxes)));
  }

  async function drawOffer() {
    const departments = await api.admin.departments(term);
    const known = new Set(departments.map((d) => d.code));
    filters.depts = filters.depts.filter((d) => known.has(d));
    const search = h('input', {
      placeholder: 'Buscar por nome ou código…', 'aria-label': 'Buscar disciplina',
      value: filters.query, type: 'search',
    });
    const daySelect = h('select', { 'aria-label': 'Dia da semana', onchange: (e) => { filters.day = e.target.value; load(); } },
      h('option', { value: '' }, 'Qualquer dia'),
      DAYS.map((d) => h('option', { value: d, selected: d === filters.day }, DAY_LABEL[d])));
    const count = h('p', { class: 'hint' });
    const tableBox = h('div', { class: 'table-wrap' });
    const panel = h('div');
    let rows = [];
    let page = 1;

    const drawTable = () => {
      const [from, to] = pageRange(rows.length, page);
      const visible = rows.slice(from, to);
      count.textContent = rows.length > PAGE
        ? `Mostrando ${from + 1}–${to} de ${rows.length} turmas.`
        : `${rows.length} turma(s).`;
      tableBox.replaceChildren(rows.length
        ? h('table', {},
          h('thead', {}, h('tr', {}, ['Disciplina', 'Depto.', 'Turma', 'Créd.', 'Dias e horários', 'Vagas', 'Matrículas', ''].map((t) => h('th', {}, t)))),
          h('tbody', {}, visible.map((r) => h('tr', { class: editing?.id === r.id ? 'active' : '' },
            h('td', {}, h('strong', {}, r.discipline_name), h('div', { class: 'muted' }, r.discipline_id)),
            h('td', {}, r.department),
            h('td', {}, r.code),
            h('td', {}, r.credits),
            h('td', {}, r.schedule),
            h('td', {}, r.capacity),
            h('td', {}, r.enrolled),
            h('td', {}, h('button', { class: 'btn small', onclick: () => { editing = r; drawTable(); drawPanel(panel, load); } }, 'Editar'))))))
        : alertBox('Nenhuma turma encontrada com esses filtros.', 'info'),
      pager(rows.length, page, (n) => { page = n; drawTable(); count.scrollIntoView({ block: 'nearest' }); }));
    };
    const load = async () => {
      rows = await api.admin.sections(term, filters);
      page = 1;
      drawTable();
    };
    let timer;
    search.addEventListener('input', () => {
      clearTimeout(timer);
      timer = setTimeout(() => { filters.query = search.value; load(); }, 250);
    });
    body.replaceChildren(
      h('div', { class: 'toolbar' },
        termSelect(() => { editing = null; drawOffer(); }),
        search,
        deptPicker(departments, load),
        daySelect,
        h('div', { class: 'spacer' }),
        h('button', { class: 'btn primary', onclick: () => { editing = {}; drawTable(); drawPanel(panel, load); } }, '+ Nova turma')),
      count,
      h('div', { class: 'admin' }, tableBox, panel));
    await load();
    drawPanel(panel, load);
  }

  function slotRow(slot = { day: 'SEG', start: '', end: '' }) {
    const row = h('div', { class: 'slot-row' },
      h('select', { 'aria-label': 'Dia', class: 'slot-day' }, DAYS.map((d) => h('option', { value: d, selected: d === slot.day }, DAY_LABEL[d]))),
      h('input', { type: 'time', class: 'slot-start', value: slot.start, 'aria-label': 'Início', step: '600' }),
      h('input', { type: 'time', class: 'slot-end', value: slot.end, 'aria-label': 'Fim', step: '600' }),
      h('button', { class: 'icon-btn', type: 'button', 'aria-label': 'Remover horário', onclick: () => row.remove() }, '×'));
    return row;
  }

  function drawPanel(panel, reload) {
    if (editing === null) {
      panel.replaceChildren(h('div', { class: 'panel hint' }, 'Selecione "Editar" em uma turma ou crie uma "Nova turma".'));
      return;
    }
    const isNew = !editing.id;
    const error = h('div');
    const slots = h('div', { class: 'slots', 'data-name': 'slots' },
      (editing.slots?.length ? editing.slots : [undefined]).map((s) => slotRow(s)));
    const form = h('form', { class: 'panel', novalidate: true },
      h('h2', {}, isNew ? 'Nova turma' : 'Editar turma'),
      h('label', { for: 'f-disc' }, 'Disciplina'),
      h('input', {
        id: 'f-disc', name: 'discipline_id', list: 'disc-options', value: editing.discipline_id || '',
        placeholder: 'Código ou nome (ex.: INF1010)', autocomplete: 'off',
      }),
      h('datalist', { id: 'disc-options' },
        disciplines.map((d) => h('option', { value: d.id }, `${d.name} · ${d.department}`))),
      h('label', { for: 'f-code' }, 'Turma'),
      h('input', { id: 'f-code', name: 'code', value: editing.code || '', placeholder: 'Ex.: 3WA' }),
      h('label', {}, 'Dias e horários'),
      slots,
      h('input', { type: 'hidden', name: 'slots' }),
      h('button', { class: 'btn link small', type: 'button', onclick: () => slots.append(slotRow()) }, '+ adicionar horário'),
      h('label', { for: 'f-cap' }, 'Capacidade de vagas'),
      h('input', { id: 'f-cap', name: 'capacity', type: 'number', min: '1', value: editing.capacity || '' }),
      error,
      h('div', { class: 'actions', style: 'display:flex;justify-content:flex-end;gap:10px;margin-top:16px' },
        h('button', { class: 'btn', type: 'button', onclick: () => { editing = null; reload(); drawPanel(panel, reload); } }, 'Cancelar'),
        h('button', { class: 'btn primary', type: 'submit' }, 'Salvar')));

    const payload = (confirm) => ({
      discipline_id: form.discipline_id.value.trim().toUpperCase(),
      code: form.code.value,
      term,
      capacity: Number(form.capacity.value) || 0,
      slots: [...slots.querySelectorAll('.slot-row')].map((r) => ({
        day: r.querySelector('.slot-day').value,
        start: r.querySelector('.slot-start').value,
        end: r.querySelector('.slot-end').value,
      })),
      confirm,
    });
    const save = async (confirm) => {
      error.replaceChildren();
      fieldErrors(form, {});
      try {
        const data = payload(confirm);
        if (isNew) await api.admin.create(data);
        else await api.admin.update(editing.id, data);
        toast(isNew ? 'Turma criada e disponibilizada aos alunos.' : 'Turma atualizada.');
        editing = null;
        await reload();
        drawPanel(panel, reload);
      } catch (err) {
        if (err.code === 'confirmacao_necessaria') {
          const ok = await confirmDialog({
            title: 'Atenção antes de salvar',
            message: err.details.avisos || err.message,
            confirmLabel: 'Salvar mesmo assim',
          });
          if (ok) save(true);
          return;
        }
        error.replaceChildren(alertBox(err.message));
        fieldErrors(form, err.details);
      }
    };
    form.addEventListener('submit', (e) => { e.preventDefault(); save(false); });
    panel.replaceChildren(form);
  }

  // ------------------------------------------------------------ demanda
  const SORTS = {
    enrolled: { label: 'Matrículas', value: (r) => r.enrolled },
    occupancy: { label: 'Ocupação', value: (r) => r.occupancy ?? -1 },
    available: { label: 'Vagas livres', value: (r) => r.available },
    capacity: { label: 'Vagas ofertadas', value: (r) => r.capacity },
    sections: { label: 'Turmas', value: (r) => r.sections ?? 0 },
    name: { label: 'Nome', value: (r) => r.discipline_name.toLowerCase() },
    department: { label: 'Departamento', value: (r) => r.department },
  };
  const SORT_PRESETS = [
    ['enrolled:desc', 'Mais matrículas'],
    ['enrolled:asc', 'Menos matrículas'],
    ['occupancy:desc', 'Maior ocupação'],
    ['occupancy:asc', 'Menor ocupação'],
    ['available:desc', 'Mais vagas livres'],
    ['capacity:desc', 'Mais vagas ofertadas'],
    ['name:asc', 'Nome (A–Z)'],
    ['department:asc', 'Departamento'],
  ];
  const demandState = { view: 'disciplina', sort: 'enrolled', dir: 'desc', onlyEnrolled: false };

  function sortRows(rows) {
    const { value } = SORTS[demandState.sort] || SORTS.enrolled;
    const sign = demandState.dir === 'asc' ? 1 : -1;
    return [...rows].sort((a, b) => {
      const x = value(a); const y = value(b);
      if (x < y) return -sign;
      if (x > y) return sign;
      return a.discipline_name.localeCompare(b.discipline_name) || (a.code || '').localeCompare(b.code || '');
    });
  }

  const pct = (v) => (v === null || v === undefined ? '—' : `${Math.round(v * 100)}%`);
  function occupancyCell(v) {
    const width = Math.min(100, Math.round((v ?? 0) * 100));
    return h('td', { class: 'occ' },
      h('div', { class: `occ-bar ${v >= 1 ? 'full' : ''}` }, h('span', { style: `width:${width}%` })),
      h('span', {}, pct(v)));
  }

  async function drawDemand() {
    const departments = await api.admin.departments(term);
    const known = new Set(departments.map((d) => d.code));
    filters.depts = filters.depts.filter((d) => known.has(d));

    const search = h('input', {
      type: 'search', placeholder: 'Buscar por nome ou código…',
      'aria-label': 'Buscar disciplina', value: filters.query,
    });
    const sortSelect = h('select', {
      'aria-label': 'Ordenar por',
      onchange: (e) => { [demandState.sort, demandState.dir] = e.target.value.split(':'); page = 1; drawTable(); },
    }, SORT_PRESETS.map(([v, label]) => h('option', { value: v, selected: v === `${demandState.sort}:${demandState.dir}` }, `Ordenar: ${label}`)));
    const onlyBox = h('label', { class: 'check inline' },
      h('input', { type: 'checkbox', checked: demandState.onlyEnrolled, onchange: (e) => { demandState.onlyEnrolled = e.target.checked; page = 1; drawTable(); } }),
      ' Só com matrículas');
    const viewTabs = h('div', { class: 'tabs small' });
    const summaryBox = h('div', { class: 'stats' });
    const count = h('p', { class: 'hint' });
    const tableBox = h('div', { class: 'table-wrap' });
    let data = { by_discipline: [], by_section: [], summary: {} };
    let page = 1;

    function drawViewTabs() {
      viewTabs.replaceChildren(
        ...[['disciplina', 'Por disciplina'], ['turma', 'Por turma']].map(([v, label]) => h('button', {
          class: `btn small ${demandState.view === v ? 'active' : ''}`,
          onclick: () => { demandState.view = v; page = 1; drawViewTabs(); drawTable(); },
        }, label)));
    }

    function drawSummary() {
      const s = data.summary;
      const stat = (label, value) => h('div', { class: 'stat' }, h('strong', {}, value), h('span', {}, label));
      summaryBox.replaceChildren(
        stat('disciplinas', s.disciplines), stat('turmas', s.sections),
        stat('matrículas', s.enrolled), stat('vagas ofertadas', s.capacity),
        stat('ocupação', pct(s.occupancy)), stat('turmas lotadas', s.full_sections));
    }

    function header(key, label) {
      if (!SORTS[key]) return h('th', {}, label);
      const active = demandState.sort === key;
      const arrow = active ? (demandState.dir === 'asc' ? ' ▲' : ' ▼') : '';
      return h('th', { 'aria-sort': active ? (demandState.dir === 'asc' ? 'ascending' : 'descending') : 'none' },
        h('button', {
          class: 'th-sort', type: 'button',
          onclick: () => {
            if (active) demandState.dir = demandState.dir === 'asc' ? 'desc' : 'asc';
            else { demandState.sort = key; demandState.dir = ['name', 'department'].includes(key) ? 'asc' : 'desc'; }
            sortSelect.value = `${demandState.sort}:${demandState.dir}`;
            page = 1;
            drawTable();
          },
        }, label + arrow));
    }

    function drawTable() {
      const byDisc = demandState.view === 'disciplina';
      let rows = byDisc ? data.by_discipline : data.by_section;
      if (demandState.onlyEnrolled) rows = rows.filter((r) => r.enrolled > 0);
      rows = sortRows(rows);
      const pages = Math.max(1, Math.ceil(rows.length / PAGE));
      if (page > pages) page = pages;
      const [from, to] = pageRange(rows.length, page);
      const visible = rows.slice(from, to);
      count.textContent = rows.length > PAGE
        ? `Mostrando ${from + 1}–${to} de ${rows.length}.` : `${rows.length} resultado(s).`;
      const cols = byDisc
        ? [['name', 'Disciplina'], ['department', 'Depto.'], ['sections', 'Turmas'], ['enrolled', 'Matrículas'],
          ['capacity', 'Vagas ofertadas'], ['available', 'Vagas livres'], ['occupancy', 'Ocupação']]
        : [['name', 'Disciplina'], ['department', 'Depto.'], ['', 'Turma'], ['enrolled', 'Matrículas'],
          ['capacity', 'Capacidade'], ['available', 'Vagas livres'], ['occupancy', 'Ocupação'], ['', 'Nº de matrícula dos alunos']];
      const discCell = (r) => h('td', {}, h('strong', {}, r.discipline_name), h('div', { class: 'muted' }, r.discipline_id));
      tableBox.replaceChildren(
        rows.length
          ? h('table', {},
            h('thead', {}, h('tr', {}, cols.map(([k, label]) => header(k, label)))),
            h('tbody', {}, visible.map((r) => (byDisc
              ? h('tr', {}, discCell(r), h('td', {}, r.department), h('td', {}, r.sections),
                h('td', {}, r.enrolled), h('td', {}, r.capacity), h('td', {}, r.available), occupancyCell(r.occupancy))
              : h('tr', {}, discCell(r), h('td', {}, r.department), h('td', {}, r.code),
                h('td', {}, r.enrolled), h('td', {}, r.capacity), h('td', {}, r.available), occupancyCell(r.occupancy),
                h('td', {}, r.registrations.join(', ') || '—'))))))
          : alertBox('Nenhum resultado com esses filtros.', 'info'),
        pager(rows.length, page, (n) => { page = n; drawTable(); count.scrollIntoView({ block: 'nearest' }); }));
    }

    const load = async () => {
      data = await api.admin.demand(term, filters);
      page = 1;
      drawSummary();
      drawTable();
    };
    let timer;
    search.addEventListener('input', () => {
      clearTimeout(timer);
      timer = setTimeout(() => { filters.query = search.value; load(); }, 250);
    });

    drawViewTabs();
    body.replaceChildren(
      h('div', { class: 'toolbar' }, termSelect(drawDemand), search, deptPicker(departments, load), sortSelect, onlyBox),
      h('p', { class: 'hint' }, 'Quantidade de matrículas registradas, como indicação de demanda. Alunos identificados apenas pelo número de matrícula.'),
      summaryBox, viewTabs, count, tableBox);
    await load();
  }

  await draw();
}

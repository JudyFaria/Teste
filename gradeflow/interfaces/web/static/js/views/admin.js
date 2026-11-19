// Controle de oferta de turmas e demanda (tela 11, RF-48 a RF-55).
import { api } from '../api.js';
import { h, alertBox, confirmDialog, fieldErrors, toast, DAY_LABEL } from '../ui.js';

const DAYS = ['SEG', 'TER', 'QUA', 'QUI', 'SEX', 'SAB'];

export async function renderAdmin(root) {
  const [terms, disciplines] = await Promise.all([api.admin.terms(), api.admin.disciplines()]);
  let term = terms[0];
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
  async function drawOffer() {
    const search = h('input', { placeholder: 'Buscar disciplina…', 'aria-label': 'Buscar disciplina' });
    const tableBox = h('div', { class: 'table-wrap' });
    const panel = h('div');
    const load = async () => {
      const rows = await api.admin.sections(term, search.value);
      tableBox.replaceChildren(rows.length
        ? h('table', {},
          h('thead', {}, h('tr', {}, ['Disciplina', 'Turma', 'Dias e horários', 'Vagas', 'Matrículas', ''].map((t) => h('th', {}, t)))),
          h('tbody', {}, rows.map((r) => h('tr', { class: editing?.id === r.id ? 'active' : '' },
            h('td', {}, h('strong', {}, r.discipline_name)),
            h('td', {}, r.code),
            h('td', {}, r.schedule),
            h('td', {}, r.capacity),
            h('td', {}, r.enrolled),
            h('td', {}, h('button', { class: 'btn small', onclick: () => { editing = r; load(); drawPanel(panel, load); } }, 'Editar'))))))
        : alertBox('Nenhuma turma encontrada para este período.', 'info'));
    };
    let timer;
    search.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(load, 250); });
    body.replaceChildren(
      h('div', { class: 'toolbar' },
        termSelect(() => { editing = null; drawOffer(); }),
        search,
        h('div', { class: 'spacer' }),
        h('button', { class: 'btn primary', onclick: () => { editing = {}; load(); drawPanel(panel, load); } }, '+ Nova turma')),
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
      h('select', { id: 'f-disc', name: 'discipline_id' },
        h('option', { value: '' }, 'Selecione…'),
        disciplines.map((d) => h('option', { value: d.id, selected: d.id === editing.discipline_id }, `${d.name} (${d.id})`))),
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
      discipline_id: form.discipline_id.value,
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
  async function drawDemand() {
    const data = await api.admin.demand(term);
    body.replaceChildren(
      h('div', { class: 'toolbar' }, termSelect(drawDemand)),
      h('p', { class: 'hint' }, 'Quantidade de matrículas registradas, como indicação de demanda. Alunos identificados apenas pelo número de matrícula.'),
      h('h2', {}, 'Por disciplina'),
      h('div', { class: 'table-wrap' }, h('table', {},
        h('thead', {}, h('tr', {}, ['Disciplina', 'Turmas', 'Matrículas', 'Vagas ofertadas'].map((t) => h('th', {}, t)))),
        h('tbody', {}, data.by_discipline.map((r) => h('tr', {},
          h('td', {}, r.discipline_name), h('td', {}, r.sections),
          h('td', {}, r.enrolled), h('td', {}, r.capacity)))))),
      h('h2', { style: 'margin-top:24px' }, 'Por turma'),
      h('div', { class: 'table-wrap' }, h('table', {},
        h('thead', {}, h('tr', {}, ['Disciplina', 'Turma', 'Matrículas', 'Capacidade', 'Nº de matrícula dos alunos'].map((t) => h('th', {}, t)))),
        h('tbody', {}, data.by_section.map((r) => h('tr', {},
          h('td', {}, r.discipline_name), h('td', {}, r.code),
          h('td', {}, r.enrolled), h('td', {}, r.capacity),
          h('td', {}, r.registrations.join(', ') || '—')))))));
  }

  await draw();
}

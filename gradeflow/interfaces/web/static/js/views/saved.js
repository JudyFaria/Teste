// Salvar e visualizar planejamentos (telas 09 e 10, RF-34 a RF-39).
import { api } from '../api.js';
import { h, alertBox, confirmDialog, formatDate, openModal, toast } from '../ui.js';

const DRAFT_KEY = 'gradeflow.saveDraft';

function readDraft() {
  try { return sessionStorage.getItem(DRAFT_KEY) || ''; } catch { return ''; }
}
function writeDraft(value) {
  try {
    if (value) sessionStorage.setItem(DRAFT_KEY, value);
    else sessionStorage.removeItem(DRAFT_KEY);
  } catch { /* sem armazenamento */ }
}

export async function openSaveDialog(ctx) {
  const courseId = ctx.state.courseId;
  let plan;
  try {
    plan = await api.plan(courseId);
  } catch (err) {
    toast(err.message, 'error');
    return;
  }
  const periods = new Set(plan.items.map((i) => i.period)).size;
  openModal((close) => {
    const error = h('div');
    const input = h('input', {
      name: 'name', maxlength: '80', value: readDraft(), placeholder: 'Ex.: Plano com IA no próximo período',
    });
    const submit = async (e) => {
      e.preventDefault();
      writeDraft(input.value);
      try {
        await api.savePlan(courseId, input.value);
        writeDraft('');
        close();
        toast('Planejamento salvo.');
      } catch (err) {
        // RF-38: avisa e preserva o planejamento para nova tentativa.
        error.replaceChildren(alertBox(`${err.message} Seu planejamento continua aqui; tente novamente.`));
      }
    };
    return h('form', { onsubmit: submit },
      h('h2', {}, 'Salvar planejamento'),
      h('label', { for: 'plan-name' }, 'Nome do planejamento'),
      Object.assign(input, { id: 'plan-name' }),
      h('div', { class: 'alert info' },
        h('strong', {}, 'Resumo: '),
        `${periods} período(s) · ${plan.items.length} disciplina(s)/código(s)`),
      error,
      h('div', { class: 'actions' },
        h('button', { class: 'btn', type: 'button', onclick: close }, 'Cancelar'),
        h('button', { class: 'btn primary', type: 'submit' }, 'Salvar')));
  });
}

export async function renderSaved(root, ctx) {
  const courseId = ctx.state.courseId;
  let items = await api.savedPlans(courseId);
  let current = items[0]?.id || null;
  const listBox = h('div');
  const previewBox = h('div');
  const message = h('div');

  root.replaceChildren(
    h('div', { class: 'page-head' }, h('h1', {}, 'Planejamentos salvos')),
    message,
    h('div', { class: 'saved' }, listBox, previewBox));

  function drawList() {
    if (!items.length) {
      listBox.replaceChildren(alertBox('Você ainda não salvou nenhum planejamento. Use "Salvar planejamento" no grafo, no catálogo ou na revisão da matrícula.', 'info'));
      previewBox.replaceChildren();
      return;
    }
    listBox.replaceChildren(...items.map((s) => h('button', {
      class: `saved-item ${s.id === current ? 'active' : ''}`,
      onclick: () => { current = s.id; drawList(); loadPreview(); },
    },
    h('strong', {}, s.name),
    h('div', { class: 'meta' }, `${formatDate(s.created_at)} · ${s.period_count} período(s) · ${s.discipline_count} disciplina(s)`))));
  }

  async function loadPreview() {
    if (!current) return;
    const data = await api.savedPlan(current);
    const cols = data.columns.filter((c) => data.items.some((i) => i.period === c.period));
    previewBox.replaceChildren(
      h('h2', {}, data.saved.name),
      h('p', { class: 'hint' }, `Salvo em ${formatDate(data.saved.created_at)}`),
      h('div', { class: 'mini-board' }, cols.map((c) => h('div', { class: 'mini-col' },
        h('h3', {}, `${c.label} · ${c.credits} cr`),
        data.items.filter((i) => i.period === c.period)
          .map((i) => h('div', { class: 'mini-card' }, i.placeholder && i.kind === 'optativa' ? `Optativa ${i.code}` : i.name))))),
      h('div', { class: 'footer-bar' },
        h('button', { class: 'btn primary', onclick: restore }, 'Restaurar como atual'),
        h('button', { class: 'btn', onclick: rename }, 'Renomear'),
        h('button', { class: 'btn danger', onclick: remove }, 'Excluir')));
  }

  async function restore() {
    const ok = await confirmDialog({
      title: 'Restaurar como atual',
      message: 'O planejamento atual do grafo será substituído por este. Se quiser guardá-lo, salve-o antes.',
      confirmLabel: 'Restaurar',
    });
    if (!ok) return;
    try {
      await api.restorePlan(current);
      toast('Planejamento restaurado no grafo.');
      ctx.navigate('planejamento');
    } catch (err) { message.replaceChildren(alertBox(err.message)); }
  }

  function rename() {
    const item = items.find((s) => s.id === current);
    openModal((close) => {
      const error = h('div');
      const input = h('input', { value: item.name, maxlength: '80', 'aria-label': 'Novo nome' });
      return h('form', {
        onsubmit: async (e) => {
          e.preventDefault();
          try {
            const updated = await api.renamePlan(current, input.value);
            items = items.map((s) => (s.id === current ? updated : s));
            close();
            drawList();
            loadPreview();
            toast('Planejamento renomeado.');
          } catch (err) { error.replaceChildren(alertBox(err.message)); }
        },
      },
      h('h2', {}, 'Renomear planejamento'), input, error,
      h('div', { class: 'actions' },
        h('button', { class: 'btn', type: 'button', onclick: close }, 'Cancelar'),
        h('button', { class: 'btn primary', type: 'submit' }, 'Salvar')));
    });
  }

  async function remove() {
    const item = items.find((s) => s.id === current);
    const ok = await confirmDialog({
      title: 'Excluir planejamento',
      message: `Excluir "${item.name}"? Esta ação não pode ser desfeita.`,
      confirmLabel: 'Excluir',
      danger: true,
    });
    if (!ok) return;
    try {
      await api.deletePlan(current);
      items = items.filter((s) => s.id !== current);
      current = items[0]?.id || null;
      drawList();
      if (current) loadPreview();
      toast('Planejamento excluído.');
    } catch (err) { message.replaceChildren(alertBox(err.message)); }
  }

  drawList();
  await loadPreview();
}

// Revisão e confirmação da matrícula (tela 08, RF-41 a RF-47).
import { api } from '../api.js';
import { h, alertBox, confirmDialog, formatDate, toast } from '../ui.js';
import { openSaveDialog } from './saved.js';

export async function renderEnrollment(root, ctx) {
  const courseId = ctx.state.courseId;
  const message = h('div');
  const reviewBox = h('div');
  const mineBox = h('div');

  root.replaceChildren(
    h('div', { class: 'page-head' },
      h('div', {},
        h('h1', {}, 'Confirmar matrícula'),
        h('div', { class: 'subtitle' }, 'Revise as turmas escolhidas. A matrícula só é registrada quando você confirmar.'))),
    message, reviewBox,
    h('h2', { style: 'margin-top:32px' }, 'Minhas matrículas'),
    mineBox);

  async function loadReview() {
    const review = await api.review(courseId);
    const rows = review.rows.map((r) => h('tr', {},
      h('td', {}, h('strong', {}, r.name), h('div', { class: 'hint' }, `${r.credits} créditos`)),
      h('td', {}, r.section ? r.section.code : '—'),
      h('td', {}, r.section ? r.section.schedule : '—'),
      h('td', {}, r.section ? `${r.section.available}/${r.section.capacity}` : '—'),
      h('td', {}, r.ok === true
        ? h('span', { class: 'check-ok' }, r.already_enrolled ? '✓ já matriculado' : '✓ OK')
        : h('div', { class: 'check-bad' }, h('ul', {}, r.problems.map((p) => h('li', {}, p)))))));
    const confirmBtn = h('button', {
      class: 'btn primary', disabled: !review.can_confirm, onclick: onConfirm,
    }, 'Confirmar matrícula');
    reviewBox.replaceChildren(
      review.rows.length
        ? h('div', { class: 'table-wrap' }, h('table', {},
          h('thead', {}, h('tr', {}, ['Disciplina', 'Turma', 'Dias e horários', 'Vagas', 'Verificação'].map((t) => h('th', {}, t)))),
          h('tbody', {}, rows)))
        : alertBox('Não há disciplinas no período atual do seu planejamento.', 'info'),
      h('div', { class: 'footer-bar' },
        h('div', {}, `Total: ${review.total_disciplines} disciplinas · ${review.total_credits} créditos (${review.term})`),
        h('div', { class: 'spacer' }),
        h('button', { class: 'btn', onclick: () => ctx.navigate('catalogo') }, '← Voltar ao catálogo'),
        h('button', { class: 'btn', onclick: () => openSaveDialog(ctx) }, 'Salvar planejamento'),
        confirmBtn),
      review.can_confirm ? null
        : h('p', { class: 'hint', style: 'margin-top:8px' }, 'Resolva os itens destacados no catálogo para liberar a confirmação.'));
  }

  async function onConfirm(e) {
    e.target.disabled = true;
    try {
      const result = await api.confirm(courseId);
      message.replaceChildren(alertBox(
        result.created
          ? `Matrícula registrada em ${result.created} turma(s).`
          : 'Nenhuma alteração: você já está matriculado nessas turmas.', 'ok'));
      toast('Matrícula confirmada.');
      await Promise.all([loadReview(), loadMine()]);
    } catch (err) {
      message.replaceChildren(alertBox(err.message));
      await loadReview();
    }
  }

  async function loadMine() {
    const mine = await api.enrollments();
    if (!mine.length) {
      mineBox.replaceChildren(h('p', { class: 'hint' }, 'Você ainda não tem matrículas registradas neste período.'));
      return;
    }
    mineBox.replaceChildren(h('div', { class: 'table-wrap' }, h('table', {},
      h('thead', {}, h('tr', {}, ['Disciplina', 'Turma', 'Dias e horários', 'Registrada em', ''].map((t) => h('th', {}, t)))),
      h('tbody', {}, mine.map((m) => h('tr', {},
        h('td', {}, m.name),
        h('td', {}, m.section?.code || '—'),
        h('td', {}, m.section?.schedule || '—'),
        h('td', {}, formatDate(m.created_at)),
        h('td', {}, h('button', {
          class: 'btn small danger',
          onclick: async () => {
            const ok = await confirmDialog({
              title: 'Cancelar matrícula',
              message: `Cancelar a matrícula em ${m.name} (turma ${m.section?.code})? A vaga será liberada.`,
              confirmLabel: 'Cancelar matrícula',
              danger: true,
            });
            if (!ok) return;
            try {
              await api.cancelEnrollment(m.id);
              toast('Matrícula cancelada e vaga liberada.');
              await Promise.all([loadReview(), loadMine()]);
            } catch (err) { message.replaceChildren(alertBox(err.message)); }
          },
        }, 'Cancelar'))))))));
  }

  await Promise.all([loadReview(), loadMine()]);
}

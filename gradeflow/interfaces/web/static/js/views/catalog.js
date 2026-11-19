// Catálogo de turmas e micro-horário (telas 06 e 07, RF-27 a RF-33, RF-40, RF-42).
import { api } from '../api.js';
import { h, alertBox, openModal, DAY_LABEL } from '../ui.js';
import { openSaveDialog } from './saved.js';

const DAYS = ['SEG', 'TER', 'QUA', 'QUI', 'SEX'];
const ROW_MIN = 30;

const toMin = (t) => {
  const [hh, mm] = t.split(':').map(Number);
  return hh * 60 + mm;
};

export async function renderCatalog(root, ctx) {
  const courseId = ctx.state.courseId;
  let data = await api.catalog(courseId);
  let preview = null; // { section, discipline, conflicts: [sectionCode] }
  const collapsed = new Set(); // disciplinas com a lista de turmas recolhida

  const message = h('div');
  const list = h('div');
  const listTools = h('div', { class: 'catalog-tools' });
  const week = h('div', { class: 'week', 'aria-label': 'Grade semanal' });
  const totals = h('div');

  root.replaceChildren(
    h('div', { class: 'page-head' },
      h('div', {},
        h('h1', {}, 'Catálogo de disciplinas e turmas'),
        h('div', { class: 'subtitle' },
          `Período atual (${data.term}) · disciplinas do seu planejamento, com horários e vagas`))),
    message,
    h('div', { class: 'catalog' }, h('div', {}, listTools, list), week),
    h('div', { class: 'footer-bar' },
      totals,
      h('div', { class: 'spacer' }),
      h('button', { class: 'btn', onclick: () => openSaveDialog(ctx) }, 'Salvar planejamento'),
      h('button', { class: 'btn primary', onclick: () => ctx.navigate('matricula') }, 'Revisar matrícula →')));

  function draw() {
    if (!data.disciplines.length) {
      list.replaceChildren(alertBox('Não há disciplinas no período atual do seu planejamento. Arraste disciplinas para a coluna "Período atual" no grafo.', 'info'));
    } else {
      list.replaceChildren(...data.disciplines.map(disciplineBox));
    }
    const ids = data.disciplines.filter((d) => !d.no_sections).map((d) => d.discipline_id);
    listTools.replaceChildren(...(ids.length > 1 ? [
      h('button', { class: 'btn link small', onclick: () => { collapsed.clear(); draw(); } }, 'Expandir todas'),
      h('button', { class: 'btn link small', onclick: () => { ids.forEach((id) => collapsed.add(id)); draw(); } }, 'Recolher todas'),
    ] : []));
    totals.textContent = `${data.total_disciplines} disciplinas · ${data.total_credits} créditos no período atual`;
    if (data.clashes.length) {
      message.replaceChildren(alertBox(`Choque de horário entre as turmas escolhidas: ${data.clashes.map((c) => c.message).join('; ')}.`));
    }
    drawWeek();
  }

  function disciplineBox(disc) {
    const id = disc.discipline_id;
    if (disc.no_sections) {
      return h('div', { class: 'disc-box', dataset: { discipline: id } },
        h('header', {}, h('span', { class: 'disc-title' }, disc.name), h('span', {}, `${disc.credits} créditos`)),
        h('div', { class: 'empty-sections' }, 'Sem turmas disponíveis neste período.'));
    }
    const isCollapsed = collapsed.has(id);
    const chosen = disc.sections.find((s) => s.selected);
    const box = h('div', { class: `disc-box ${isCollapsed ? 'collapsed' : ''}`, dataset: { discipline: id } },
      h('header', {},
        h('button', {
          class: 'disc-toggle', type: 'button', 'aria-expanded': String(!isCollapsed),
          title: isCollapsed ? 'Mostrar turmas' : 'Ocultar turmas',
          onclick: () => { if (isCollapsed) collapsed.delete(id); else collapsed.add(id); draw(); },
        },
        h('span', { class: 'chevron', 'aria-hidden': 'true' }, isCollapsed ? '▸' : '▾'),
        h('span', { class: 'disc-title' }, disc.name)),
        h('span', {}, `${disc.credits} créditos`)));
    if (isCollapsed) {
      box.append(h('div', { class: 'disc-summary' }, chosen
        ? `Turma ${chosen.code} · ${chosen.schedule}`
        : `${disc.sections.length} turma(s) · nenhuma escolhida`));
      return box;
    }
    for (const s of disc.sections) {
      const full = s.available === 0 && !s.enrolled_by_me;
      const input = h('input', {
        type: 'radio', name: `sec-${disc.discipline_id}`, value: s.id,
        checked: s.selected, disabled: full,
        onchange: () => choose(disc, s),
      });
      box.append(h('label', { class: `section-row ${full ? 'full' : ''}` },
        input,
        h('span', {}, `Turma ${s.code} · ${s.schedule}`),
        s.enrolled_by_me ? h('span', { class: 'mine' }, 'matriculado') : null,
        h('span', { class: 'seats' }, full ? 'sem vagas' : `vagas ${s.available}/${s.capacity}`)));
    }
    if (disc.sections.some((s) => s.selected)) {
      box.append(h('div', { style: 'padding:6px 12px;border-top:1px solid var(--line)' },
        h('button', { class: 'btn link small', onclick: () => choose(disc, null) }, 'Remover escolha')));
    }
    return box;
  }

  async function choose(disc, section) {
    try {
      data = await api.select(courseId, disc.discipline_id, section ? section.id : null);
      message.replaceChildren();
      draw();
    } catch (err) {
      if (err.code === 'choque_horario') {
        showClash(disc, section, err);
      } else {
        message.replaceChildren(alertBox(err.message));
      }
      draw();
    }
  }

  function showClash(disc, section, err) {
    const conflicts = err.details.conflitos || [];
    preview = { section, discipline: disc, conflicts: conflicts.map((c) => c.outra_turma) };
    draw();
    openModal((close) => h('div', {},
      h('h2', {}, 'Choque de horário'),
      h('p', {}, `A turma ${section.code} de ${disc.name} conflita com:`),
      h('ul', { class: 'conflicts' }, conflicts.map((c) => h('li', {},
        `${c.outra_disciplina} — turma ${c.outra_turma} (${c.outro_horario}), no horário ${c.horario}`))),
      h('div', { class: 'actions' },
        h('button', { class: 'btn', onclick: close }, 'Cancelar'),
        h('button', {
          class: 'btn primary',
          onclick: () => {
            close();
            if (collapsed.delete(disc.discipline_id)) draw();
            const box = list.querySelector(`[data-discipline="${disc.discipline_id}"]`);
            box?.classList.add('focus');
            box?.scrollIntoView({ behavior: 'smooth', block: 'center' });
            box?.querySelector('input:not([disabled])')?.focus();
            setTimeout(() => box?.classList.remove('focus'), 2500);
          },
        }, 'Escolher outra turma'))),
    { onClose: () => { preview = null; draw(); } });
  }

  function drawWeek() {
    const blocks = [];
    for (const disc of data.disciplines) {
      for (const s of disc.sections) {
        if (s.selected) blocks.push({ disc, section: s, clash: preview?.conflicts.includes(s.code) });
      }
    }
    if (preview) blocks.push({ disc: preview.discipline, section: preview.section, clash: true, preview: true });
    const clashIds = new Set(data.clashes.flatMap((c) => c.sections));
    let start = 8 * 60;
    let end = 19 * 60;
    for (const b of blocks) {
      for (const slot of b.section.slots) {
        start = Math.min(start, Math.floor(toMin(slot.start) / 60) * 60);
        end = Math.max(end, Math.ceil(toMin(slot.end) / 60) * 60);
      }
    }
    const rows = (end - start) / ROW_MIN;
    const grid = h('div', {
      class: 'week-grid',
      style: `grid-template-rows: auto repeat(${rows}, 22px)`,
    });
    grid.append(h('div', {}), ...DAYS.map((d) => h('div', { class: 'week-head' }, DAY_LABEL[d])));
    for (let r = 0; r < rows; r += 1) {
      const minute = start + r * ROW_MIN;
      grid.append(h('div', {
        class: 'week-hour', style: `grid-row:${r + 2};grid-column:1`,
      }, minute % 60 === 0 ? `${String(minute / 60).padStart(2, '0')}h` : ''));
      DAYS.forEach((_, i) => grid.append(h('div', {
        class: 'week-cell', style: `grid-row:${r + 2};grid-column:${i + 2}`,
      })));
    }
    for (const b of blocks) {
      for (const slot of b.section.slots) {
        const col = DAYS.indexOf(slot.day);
        if (col < 0) continue;
        const r1 = (toMin(slot.start) - start) / ROW_MIN + 2;
        const r2 = (toMin(slot.end) - start) / ROW_MIN + 2;
        const clash = b.clash || clashIds.has(b.section.id);
        grid.append(h('div', {
          class: `week-block ${clash ? 'clash' : ''} ${b.preview ? 'preview' : ''}`,
          style: `grid-column:${col + 2};grid-row:${Math.floor(r1)} / ${Math.ceil(r2)}`,
          title: `${b.disc.name} · ${b.section.code} · ${slot.start}–${slot.end}`,
        }, h('strong', {}, b.disc.name), b.section.code));
      }
    }
    week.replaceChildren(grid);
  }

  draw();
}

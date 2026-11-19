// Grafo de planejamento (telas 02 a 05, RF-15 a RF-26) e importação (tela 03).
import { api } from '../api.js';
import { h, alertBox, icons, openModal, toast } from '../ui.js';
import { openSaveDialog } from './saved.js';

const SVG_NS = 'http://www.w3.org/2000/svg';
const DRAG_THRESHOLD = 6;

export async function renderPlan(root, ctx, { openImport = false } = {}) {
  const courseId = ctx.state.courseId;
  let plan = await api.plan(courseId);
  let selected = null;
  let invalidTimer;

  const message = h('div');
  const summary = h('div', { class: 'elective-summary' });
  const board = h('div', { class: 'board' });
  const boardWrap = h('div', { class: 'board-wrap' }, board);

  root.replaceChildren(
    h('div', { class: 'page-head' },
      h('div', {},
        h('h1', {}, 'Planejamento de períodos'),
        h('div', { class: 'subtitle' }, plan.imported
          ? 'Disciplinas do seu "falta cursar", nos períodos indicados pela universidade.'
          : `Grade sugerida pela universidade (vigência ${plan.curriculum_year}).`)),
      h('div', { class: 'spacer' }),
      h('button', { class: 'btn', onclick: () => openSaveDialog(ctx) }, 'Salvar planejamento'),
      h('button', { class: 'btn primary', onclick: () => ctx.navigate('catalogo') }, 'Ir para matrícula →')),
    message,
    boardWrap,
    h('p', { class: 'hint', style: 'margin-top:12px' },
      'Clique em uma disciplina para ver seus pré e co-requisitos. Arraste um cartão para outro período para movê-la.'),
    h('div', { class: 'legend' },
      legendLine(false, 'pré-requisito'),
      legendLine(true, 'co-requisito'),
      summary));

  // ---------------------------------------------------------------- desenho
  function itemById(id) { return plan.items.find((i) => i.id === id); }

  function relatedIds(id) {
    const ids = new Set();
    for (const e of plan.edges) {
      if (e.from === id) ids.add(e.to);
      if (e.to === id) ids.add(e.from);
    }
    return ids;
  }

  function draw() {
    const related = selected ? relatedIds(selected) : new Set();
    board.classList.toggle('focus', Boolean(selected));
    board.replaceChildren(
      ...plan.columns.map((col) => {
        const items = plan.items.filter((i) => i.period === col.period);
        const near = col.credits >= plan.credit_limit - 4;
        return h('section', {
          class: `column ${col.period === 0 ? 'current' : ''}`,
          dataset: { period: col.period }, 'aria-label': col.label,
        },
        h('div', { class: 'column-head' }, col.label,
          col.period === 0 ? h('span', { class: 'badge' }, 'atual') : null),
        h('div', { class: `column-credits ${near ? 'near' : ''}` },
          `${col.credits} créditos`),
        items.map((item) => card(item, related)));
      }),
    );
    const e = plan.electives;
    summary.textContent = `Eletivas contabilizadas: livre ${e.counted_free}/${e.max_free} cr · `
      + `orientação ${e.counted_orientation}/${e.max_orientation} cr`
      + (e.excess ? ` · ${e.excess} cr excedentes (cursáveis, não contabilizados)` : '');
    requestAnimationFrame(drawArrows);
  }

  function card(item, related) {
    const classes = ['card'];
    if (item.placeholder) classes.push('placeholder');
    if (item.kind === 'eletiva' && !item.placeholder) classes.push('elective-added');
    if (item.id === selected) classes.push('selected');
    if (related.has(item.id)) classes.push('related');
    const tools = [];
    if (item.kind === 'optativa') {
      tools.push(h('button', {
        class: 'icon-btn', title: 'Escolher optativa', 'aria-label': `Escolher disciplina para ${item.code}`,
        onclick: () => openOptative(item),
      }, icons.swap()));
    }
    if (item.kind === 'eletiva' && item.placeholder) {
      tools.push(h('button', {
        class: 'icon-btn', title: 'Buscar eletiva', 'aria-label': `Buscar disciplinas para ${item.code}`,
        onclick: () => openElective(item),
      }, icons.planet()));
    }
    if (item.kind === 'eletiva' && !item.placeholder) {
      tools.push(h('button', {
        class: 'icon-btn', title: 'Remover eletiva', 'aria-label': `Remover ${item.name}`,
        onclick: () => removeElective(item),
      }, icons.close()));
    }
    if (tools.length) classes.push('has-tools');
    let meta = `${item.credits} créditos`;
    let tag = null;
    let name = item.name;
    if (item.kind === 'optativa') {
      tag = `Optativa · ${item.code}`;
      if (item.placeholder) { name = 'Escolha a disciplina'; }
    } else if (item.kind === 'eletiva' && item.placeholder) {
      tag = `Eletiva · ${item.code}`;
      name = item.credits ? `Faltam ${item.credits} créditos` : 'Créditos completos';
      meta = `${item.added_credits}/${item.min_credits} créditos adicionados`;
    } else if (item.kind === 'eletiva') {
      tag = `Eletiva${item.orientation ? ' de orientação' : ' livre'} · ${item.code}`;
    }
    const el = h('article', {
      class: classes.join(' '), dataset: { id: item.id }, tabindex: '0',
      'aria-label': `${name}, ${meta}`, title: item.syllabus || '',
    },
    tag ? h('div', { class: 'tag' }, tag) : null,
    h('div', { class: 'name' }, name),
    h('div', { class: 'meta' }, meta),
    tools.length ? h('div', { class: 'tools' }, tools) : null);
    enableDrag(el, item);
    el.addEventListener('keydown', (e) => keyboardMove(e, item));
    return el;
  }

  function drawArrows() {
    board.querySelector('svg.arrows')?.remove();
    const svg = document.createElementNS(SVG_NS, 'svg');
    svg.setAttribute('class', 'arrows');
    svg.setAttribute('width', board.scrollWidth);
    svg.setAttribute('height', board.scrollHeight);
    svg.innerHTML = `<defs>
      <marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
        <path d="M0 0L10 5L0 10z" fill="#a1a1aa"/></marker>
      <marker id="arr-hl" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
        <path d="M0 0L10 5L0 10z" fill="#f97316"/></marker></defs>`;
    const base = board.getBoundingClientRect();
    for (const edge of plan.edges) {
      const a = board.querySelector(`[data-id="${edge.from}"]`);
      const b = board.querySelector(`[data-id="${edge.to}"]`);
      if (!a || !b) continue;
      const ra = a.getBoundingClientRect();
      const rb = b.getBoundingClientRect();
      const hl = selected && (edge.from === selected || edge.to === selected);
      let d;
      if (Math.abs(ra.left - rb.left) < 5) {
        const x = ra.right - base.left;
        const y1 = ra.top + ra.height / 2 - base.top;
        const y2 = rb.top + rb.height / 2 - base.top;
        d = `M${x} ${y1} C${x + 22} ${y1}, ${x + 22} ${y2}, ${x} ${y2}`;
      } else {
        const x1 = ra.right - base.left;
        const y1 = ra.top + ra.height / 2 - base.top;
        const x2 = rb.left - base.left;
        const y2 = rb.top + rb.height / 2 - base.top;
        const dx = Math.max(30, (x2 - x1) / 2);
        d = `M${x1} ${y1} C${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`;
      }
      const path = document.createElementNS(SVG_NS, 'path');
      path.setAttribute('d', d);
      path.setAttribute('fill', 'none');
      path.setAttribute('stroke', hl ? '#f97316' : '#a1a1aa');
      path.setAttribute('stroke-width', hl ? '2.5' : '1.5');
      path.setAttribute('marker-end', `url(#${hl ? 'arr-hl' : 'arr'})`);
      if (edge.type === 'co') path.setAttribute('stroke-dasharray', '5 4');
      if (selected && !hl) path.setAttribute('opacity', '0.2');
      svg.append(path);
    }
    board.prepend(svg);
  }

  // ------------------------------------------------------------ movimentação
  function enableDrag(el, item) {
    el.addEventListener('pointerdown', (e) => {
      if (e.button !== 0 || e.target.closest('button')) return;
      const startX = e.clientX;
      const startY = e.clientY;
      let ghost = null;
      let target = null;
      el.setPointerCapture(e.pointerId);

      const columnAt = (x, y) => document.elementFromPoint(x, y)?.closest('.column');
      const onMove = (ev) => {
        if (!ghost) {
          if (Math.hypot(ev.clientX - startX, ev.clientY - startY) < DRAG_THRESHOLD) return;
          ghost = el.cloneNode(true);
          ghost.classList.add('drag-ghost');
          ghost.classList.remove('selected', 'related');
          document.body.append(ghost);
          el.classList.add('dragging');
        }
        ghost.style.left = `${ev.clientX - 90}px`;
        ghost.style.top = `${ev.clientY - 20}px`;
        const col = columnAt(ev.clientX, ev.clientY);
        if (col !== target) {
          target?.classList.remove('drop-target');
          target = col;
          target?.classList.add('drop-target');
        }
        const rect = boardWrap.getBoundingClientRect();
        if (ev.clientX > rect.right - 40) boardWrap.scrollLeft += 12;
        if (ev.clientX < rect.left + 40) boardWrap.scrollLeft -= 12;
      };
      const onUp = () => {
        el.removeEventListener('pointermove', onMove);
        el.removeEventListener('pointerup', onUp);
        el.removeEventListener('pointercancel', onUp);
        if (!ghost) {
          selected = selected === item.id ? null : item.id;
          draw();
          return;
        }
        ghost.remove();
        el.classList.remove('dragging');
        target?.classList.remove('drop-target');
        if (target && Number(target.dataset.period) !== item.period) {
          doMove(item, Number(target.dataset.period));
        }
      };
      el.addEventListener('pointermove', onMove);
      el.addEventListener('pointerup', onUp);
      el.addEventListener('pointercancel', onUp);
    });
  }

  // Acessibilidade: setas esquerda/direita movem o cartão selecionado.
  function keyboardMove(e, item) {
    if (e.target !== e.currentTarget) return; // teclas nos botões do cartão
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      selected = selected === item.id ? null : item.id;
      draw();
      board.querySelector(`[data-id="${item.id}"]`)?.focus();
    } else if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
      e.preventDefault();
      const target = item.period + (e.key === 'ArrowRight' ? 1 : -1);
      if (target >= 0) doMove(item, target, true);
    }
  }

  async function doMove(item, target, refocus = false) {
    clearTimeout(invalidTimer);
    board.querySelectorAll('.column.invalid').forEach((c) => c.classList.remove('invalid'));
    try {
      plan = await api.move(courseId, item.id, target);
      message.replaceChildren();
      draw();
      if (refocus) board.querySelector(`[data-id="${item.id}"]`)?.focus();
    } catch (err) {
      showRejection(err, target);
    }
  }

  function showRejection(err, target) {
    message.replaceChildren(alertBox(
      `Movimentação não aplicada. ${err.message}`));
    const col = board.querySelector(`.column[data-period="${target}"]`);
    if (col) {
      col.classList.add('invalid');
      invalidTimer = setTimeout(() => col.classList.remove('invalid'), 3500);
    }
  }

  // ------------------------------------------------- optativas e eletivas
  function openOptative(item) {
    openModal((close) => {
      const error = h('div');
      let choice = item.discipline_id;
      const list = h('ul', { class: 'option-list' }, item.options.map((o) => h('li', {},
        h('label', { style: 'display:flex;gap:8px;font-weight:400;margin:0;cursor:pointer' },
          h('input', {
            type: 'radio', name: 'opt', value: o.id, checked: o.id === choice,
            style: 'width:auto', onchange: () => { choice = o.id; },
          }),
          `${o.name} (${o.id})`),
        h('span', { class: 'hint' }, `${o.credits} créditos`))));
      const submit = async () => {
        if (!choice) { error.replaceChildren(alertBox('Selecione uma disciplina.')); return; }
        try {
          plan = await api.chooseOptative(courseId, item.id, choice);
          close();
          draw();
          toast('Optativa escolhida.');
        } catch (err) { error.replaceChildren(alertBox(err.message)); }
      };
      return h('div', {},
        h('h2', {}, `Optativa ${item.code}`),
        h('p', { class: 'hint' }, 'Escolha a disciplina do conjunto de optativas que você vai cursar.'),
        list, error,
        h('div', { class: 'actions' },
          h('button', { class: 'btn', onclick: close }, 'Cancelar'),
          h('button', { class: 'btn primary', onclick: submit }, 'Escolher')));
    });
  }

  function openElective(holder) {
    openModal((close) => {
      const error = h('div');
      const status = h('p', { class: 'hint' });
      const added = h('ul', { class: 'option-list' });
      const results = h('ul', { class: 'option-list' });
      const search = h('input', { placeholder: 'Buscar disciplina de qualquer curso…', 'aria-label': 'Buscar disciplina' });

      const refresh = () => {
        const current = plan.items.find((i) => i.id === holder.id) || holder;
        status.textContent = `Exige ${current.min_credits} créditos · adicionados ${current.added_credits}`
          + (current.credits ? ` · faltam ${current.credits}` : ' · completo');
        added.replaceChildren(...plan.items
          .filter((i) => i.code_id === holder.code_id && !i.placeholder)
          .map((i) => h('li', {}, `${i.name} (${i.discipline_id}) · ${i.credits} cr`,
            h('button', {
              class: 'btn small danger',
              onclick: async () => {
                try { plan = await api.removeElective(courseId, i.id); draw(); refresh(); } catch (err) { error.replaceChildren(alertBox(err.message)); }
              },
            }, 'Remover'))));
      };
      let timer;
      search.addEventListener('input', () => {
        clearTimeout(timer);
        timer = setTimeout(async () => {
          const found = await api.searchDisciplines(search.value);
          results.replaceChildren(...found.map((d) => h('li', {},
            h('span', {}, `${d.name} (${d.id}) · ${d.credits} cr`),
            h('button', {
              class: 'btn small',
              onclick: async () => {
                try {
                  plan = await api.addElective(courseId, holder.id, d.id);
                  error.replaceChildren();
                  draw();
                  refresh();
                  toast(`${d.name} adicionada.`);
                } catch (err) { error.replaceChildren(alertBox(err.message)); }
              },
            }, 'Adicionar'))));
          if (!found.length && search.value.trim().length >= 2) {
            results.append(h('li', { class: 'hint' }, 'Nenhuma disciplina encontrada.'));
          }
        }, 250);
      });
      refresh();
      return h('div', {},
        h('h2', {}, `Eletiva ${holder.code}`),
        status,
        h('p', { class: 'hint' }, 'Contam no máximo 12 créditos de eletiva livre e 16 de eletiva de orientação; o excedente pode ser cursado, mas não é contabilizado.'),
        h('h3', {}, 'Adicionadas'), added,
        h('label', {}, 'Buscar'), search, results, error,
        h('div', { class: 'actions' }, h('button', { class: 'btn primary', onclick: close }, 'Concluir')));
    });
  }

  async function removeElective(item) {
    try {
      plan = await api.removeElective(courseId, item.id);
      draw();
      toast(`${item.name} removida.`);
    } catch (err) {
      message.replaceChildren(alertBox(err.message));
    }
  }

  // -------------------------------------------------------- importação
  function openImporter() {
    openModal((close) => {
      let file = null;
      const error = h('div');
      const fileName = h('div', { class: 'file' });
      const input = h('input', { type: 'file', accept: '.xlsx', hidden: true });
      const setFile = (f) => {
        file = f;
        fileName.textContent = f ? f.name : '';
        error.replaceChildren();
      };
      input.addEventListener('change', () => setFile(input.files[0]));
      const zone = h('div', { class: 'dropzone' },
        h('div', {}, 'Arraste aqui o arquivo falta_cursar.xlsx'),
        h('div', {}, 'ou'),
        h('button', { class: 'btn', type: 'button', onclick: () => input.click() }, 'Selecionar arquivo'),
        fileName, input);
      zone.addEventListener('dragover', (e) => { e.preventDefault(); zone.classList.add('over'); });
      zone.addEventListener('dragleave', () => zone.classList.remove('over'));
      zone.addEventListener('drop', (e) => {
        e.preventDefault();
        zone.classList.remove('over');
        setFile(e.dataTransfer.files[0]);
      });
      const submit = async (e) => {
        if (!file) { error.replaceChildren(alertBox('Selecione o arquivo .xlsx exportado do SAU.')); return; }
        e.target.disabled = true;
        try {
          plan = await api.importPending(courseId, file);
          toast(`Falta cursar importado: ${plan.imported_count} disciplina(s) posicionadas no grafo.`);
          close(); // volta ao grafo, já com o planejamento importado
        } catch (err) {
          error.replaceChildren(alertBox(err.message));
          e.target.disabled = false;
        }
      };
      return h('div', {},
        h('h2', {}, 'Importar Falta Cursar'),
        h('p', { class: 'hint' }, 'Envie a planilha .xlsx gerada pelo SAU. As disciplinas pendentes serão posicionadas no grafo nos períodos indicados pela universidade.'),
        zone, error,
        h('div', { class: 'actions' },
          h('button', { class: 'btn', onclick: close }, 'Cancelar'),
          h('button', { class: 'btn primary', onclick: submit }, 'Importar')));
    }, { onClose: () => { if (location.hash === '#/importar') ctx.navigate('planejamento'); } });
  }

  draw();
  const onResize = () => requestAnimationFrame(drawArrows);
  window.addEventListener('resize', onResize);
  window.addEventListener('hashchange', () => window.removeEventListener('resize', onResize), { once: true });
  if (openImport) openImporter();
}

function legendLine(dashed, label) {
  const span = document.createElement('span');
  span.innerHTML = `<svg width="38" height="10" aria-hidden="true"><line x1="0" y1="5" x2="30" y2="5" stroke="#3f3f46" stroke-width="2" ${dashed ? 'stroke-dasharray="4 3"' : ''}/><path d="M30 1L38 5L30 9z" fill="#3f3f46"/></svg>`;
  span.append(label);
  return span;
}

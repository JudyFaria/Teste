// Ponto de entrada: estado global, roteamento por hash e layout.
import { api, setUnauthorizedHandler } from './api.js';
import { h, openModal, toast, alertBox } from './ui.js';
import { renderLogin, renderRegister } from './views/auth.js';
import { renderPlan } from './views/plan.js';
import { renderCatalog } from './views/catalog.js';
import { renderEnrollment } from './views/enrollment.js';
import { renderSaved } from './views/saved.js';
import { renderAdmin } from './views/admin.js';

const app = document.getElementById('app');

export const state = {
  user: null,
  courseId: null,
};

const STUDENT_MENU = [
  ['planejamento', 'Planejamento (grafo)', renderPlan],
  ['importar', 'Importar Falta Cursar', (el, ctx) => renderPlan(el, ctx, { openImport: true })],
  ['catalogo', 'Catálogo e turmas', renderCatalog],
  ['matricula', 'Matrícula', renderEnrollment],
  ['salvos', 'Planejamentos salvos', renderSaved],
];
const ADMIN_MENU = [
  ['oferta', 'Oferta de turmas', renderAdmin],
];

function storedCourse() {
  try { return localStorage.getItem('gradeflow.course'); } catch { return null; }
}
function storeCourse(id) {
  try { localStorage.setItem('gradeflow.course', id); } catch { /* sem armazenamento */ }
}

export function setUser(user) {
  state.user = user;
  if (!user) { state.courseId = null; return; }
  const ids = user.courses.map((c) => c.id);
  const wanted = state.courseId || storedCourse();
  state.courseId = ids.includes(wanted) ? wanted : ids[0] || null;
}

export function navigate(route) {
  if (location.hash === `#/${route}`) render();
  else location.hash = `#/${route}`;
}

const ctx = { state, navigate, setUser, render: () => render() };

setUnauthorizedHandler(() => {
  setUser(null);
  toast('Sua sessão terminou. Entre novamente.', 'error');
  navigate('login');
});

function currentRoute() {
  return location.hash.replace(/^#\/?/, '') || '';
}

function topbar() {
  const user = state.user;
  const bar = h('header', { class: 'topbar' },
    h('button', {
      class: 'icon-btn menu-toggle', 'aria-label': 'Abrir menu',
      onclick: () => document.querySelector('.sidebar')?.classList.toggle('open'),
    }, '☰'),
    h('div', { class: 'brand' }, 'GradeFlow'));
  if (user.role === 'aluno') {
    const select = h('select', { 'aria-label': 'Curso', onchange: onCourseChange },
      user.courses.map((c) => h('option', { value: c.id, selected: c.id === state.courseId }, c.name)),
      h('option', { value: '__add__' }, '+ Vincular outro curso'));
    bar.append(select);
  }
  bar.append(
    h('div', { class: 'spacer' }),
    h('span', { class: 'who' }, user.role === 'aluno' ? `Aluno · ${user.username}` : 'Coordenação'),
    h('div', { class: 'avatar', title: user.email }, user.username.slice(0, 1).toUpperCase()),
    h('button', { class: 'btn small', onclick: logout }, 'Sair'));
  return bar;
}

function onCourseChange(e) {
  if (e.target.value === '__add__') {
    e.target.value = state.courseId;
    openLinkCourse();
    return;
  }
  state.courseId = e.target.value;
  storeCourse(state.courseId);
  render();
}

function openLinkCourse() {
  openModal((close) => {
    const list = h('div', { class: 'course-list' });
    const error = h('div');
    const search = h('input', { placeholder: 'Buscar curso…', 'aria-label': 'Buscar curso' });
    let chosen = null;
    const load = async () => {
      const courses = await api.courses(search.value);
      const mine = new Set(state.user.courses.map((c) => c.id));
      list.replaceChildren(...courses.filter((c) => !mine.has(c.id)).map((c) => h('label', {},
        h('input', { type: 'radio', name: 'course', onchange: () => { chosen = c.id; } }),
        c.name, h('span', { class: 'level' }, c.level === 'pos' ? 'Pós-graduação' : 'Graduação'))));
      if (!list.children.length) list.append(h('p', { class: 'hint', style: 'padding:8px' }, 'Nenhum curso encontrado.'));
    };
    search.addEventListener('input', load);
    load();
    const submit = async () => {
      if (!chosen) { error.replaceChildren(alertBox('Selecione um curso.')); return; }
      try {
        const user = await api.linkCourse(chosen);
        state.courseId = chosen;
        storeCourse(chosen);
        setUser(user);
        close();
        toast('Curso vinculado. A grade mais atual foi carregada.');
        navigate('planejamento');
      } catch (err) { error.replaceChildren(alertBox(err.message)); }
    };
    return h('div', {},
      h('h2', {}, 'Vincular outro curso'),
      h('p', { class: 'hint' }, 'Os cursos já vinculados são mantidos. A grade curricular mais atual do novo curso será carregada automaticamente.'),
      search, list, error,
      h('div', { class: 'actions' },
        h('button', { class: 'btn', onclick: close }, 'Cancelar'),
        h('button', { class: 'btn primary', onclick: submit }, 'Vincular')));
  });
}

async function logout() {
  try { await api.logout(); } catch { /* ignora */ }
  setUser(null);
  navigate('login');
}

function layout(menu, active) {
  const content = h('main', { class: 'content' });
  const sidebar = h('nav', { class: 'sidebar', 'aria-label': 'Menu' },
    menu.map(([route, label]) => h('a', {
      href: `#/${route}`, class: route === active ? 'active' : '',
    }, label)));
  app.replaceChildren(topbar(), h('div', { class: 'shell' }, sidebar, content));
  return content;
}

let renderId = 0;
export async function render() {
  const id = ++renderId;
  const route = currentRoute();
  if (!state.user) {
    if (route === 'cadastro') return renderRegister(app, ctx);
    if (route !== 'login') { location.hash = '#/login'; return; }
    return renderLogin(app, ctx);
  }
  const menu = state.user.role === 'coordenacao' ? ADMIN_MENU : STUDENT_MENU;
  const entry = menu.find(([r]) => r === route);
  if (!entry) { navigate(menu[0][0]); return; }
  const content = layout(menu, entry[0]);
  try {
    await entry[2](content, ctx);
  } catch (err) {
    if (id === renderId) content.replaceChildren(alertBox(err.message));
  }
}

window.addEventListener('hashchange', render);

(async function start() {
  try {
    setUser(await api.me());
  } catch {
    setUser(null);
  }
  render();
}());

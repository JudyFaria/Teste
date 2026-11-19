// Telas de login e de cadastro com seleção de curso (tela 01, RF-01 a RF-09).
import { api } from '../api.js';
import { h, alertBox, fieldErrors, toast } from '../ui.js';

export function renderLogin(root, ctx) {
  const error = h('div');
  const form = h('form', { novalidate: true },
    h('label', { for: 'login' }, 'E-mail ou usuário'),
    h('input', { id: 'login', name: 'login', autocomplete: 'username', required: true }),
    h('label', { for: 'password' }, 'Senha'),
    h('input', { id: 'password', name: 'password', type: 'password', autocomplete: 'current-password', required: true }),
    error,
    h('div', { class: 'actions' },
      h('a', { href: '#/cadastro' }, 'Criar conta'),
      h('button', { class: 'btn primary', type: 'submit' }, 'Entrar')));
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(form));
    try {
      ctx.setUser(await api.login(data));
      ctx.navigate(ctx.state.user.role === 'coordenacao' ? 'oferta' : 'planejamento');
    } catch (err) {
      error.replaceChildren(alertBox(err.message));
    }
  });
  root.replaceChildren(h('div', { class: 'auth-wrap' },
    h('div', { class: 'auth-card' },
      h('div', { class: 'brand' }, 'GradeFlow'),
      h('p', { class: 'hint' }, 'Entre para planejar seus períodos e se matricular.'),
      form)));
  form.querySelector('input').focus();
}

export function renderRegister(root, ctx) {
  const error = h('div');
  const list = h('div', { class: 'course-list', role: 'radiogroup', 'aria-label': 'Cursos' });
  const search = h('input', { placeholder: 'Buscar curso pelo nome…', 'aria-label': 'Buscar curso' });

  const loadCourses = async () => {
    const checked = list.querySelector('input:checked')?.value;
    const courses = await api.courses(search.value);
    list.replaceChildren(...courses.map((c) => h('label', {},
      h('input', { type: 'radio', name: 'course_id', value: c.id, checked: c.id === checked }),
      c.name,
      h('span', { class: 'level' }, c.level === 'pos' ? 'Pós-graduação' : 'Graduação'))));
    if (!courses.length) list.append(h('p', { class: 'hint', style: 'padding:8px' }, 'Nenhum curso encontrado.'));
  };
  search.addEventListener('input', loadCourses);

  const form = h('form', { novalidate: true },
    h('label', { for: 'email' }, 'E-mail'),
    h('input', { id: 'email', name: 'email', type: 'email', autocomplete: 'email' }),
    h('label', { for: 'username' }, 'Usuário'),
    h('input', { id: 'username', name: 'username', autocomplete: 'username' }),
    h('label', { for: 'password' }, 'Senha'),
    h('input', { id: 'password', name: 'password', type: 'password', autocomplete: 'new-password' }),
    h('label', {}, 'Curso'),
    search,
    list,
    h('p', { class: 'hint', style: 'margin-top:8px' },
      'ⓘ Ao concluir o cadastro, a grade curricular mais atual do curso será carregada automaticamente.'),
    error,
    h('div', { class: 'actions' },
      h('a', { href: '#/login' }, 'Já tenho conta'),
      h('button', { class: 'btn primary', type: 'submit' }, 'Criar conta')));

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(form));
    data.course_id = data.course_id || '';
    fieldErrors(form, {});
    try {
      ctx.setUser(await api.register(data));
      toast('Conta criada! Esta é a grade sugerida para o seu curso.');
      ctx.navigate('planejamento');
    } catch (err) {
      error.replaceChildren(alertBox(err.message));
      fieldErrors(form, err.details);
    }
  });

  root.replaceChildren(h('div', { class: 'auth-wrap' },
    h('div', { class: 'auth-card' },
      h('div', { class: 'brand' }, 'GradeFlow'),
      h('h1', {}, 'Cadastrar-se'),
      form)));
  loadCourses();
}

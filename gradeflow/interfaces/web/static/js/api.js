// Cliente HTTP da API do GradeFlow.

export class ApiError extends Error {
  constructor(status, body) {
    super(body?.detail || 'Não foi possível concluir a operação.');
    this.status = status;
    this.code = body?.code;
    this.details = body?.details || {};
  }
}

let onUnauthorized = () => {};
export function setUnauthorizedHandler(fn) { onUnauthorized = fn; }

async function request(method, url, body, { raw = false } = {}) {
  const opts = { method, credentials: 'same-origin', headers: {} };
  if (body instanceof FormData) {
    opts.body = body;
  } else if (body !== undefined) {
    opts.headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(body);
  }
  let res;
  try {
    res = await fetch(url, opts);
  } catch {
    throw new ApiError(0, { detail: 'Sem conexão com o servidor. Tente novamente.' });
  }
  if (res.status === 204) return null;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new ApiError(res.status, data);
    if (res.status === 401 && !raw) onUnauthorized(err);
    throw err;
  }
  return data;
}

const q = (params) => new URLSearchParams(params).toString();

export const api = {
  courses: (query = '') => request('GET', `/api/courses?${q({ q: query })}`),
  register: (data) => request('POST', '/api/auth/register', data),
  login: (data) => request('POST', '/api/auth/login', data, { raw: true }),
  logout: () => request('POST', '/api/auth/logout'),
  me: () => request('GET', '/api/auth/me', undefined, { raw: true }),
  linkCourse: (courseId) => request('POST', '/api/me/courses', { course_id: courseId }),

  plan: (courseId) => request('GET', `/api/plan?${q({ course_id: courseId })}`),
  move: (courseId, itemId, target) => request('POST', '/api/plan/moves',
    { course_id: courseId, item_id: itemId, target_period: target }),
  chooseOptative: (courseId, itemId, disciplineId) => request('POST',
    `/api/plan/items/${itemId}/optative`, { course_id: courseId, discipline_id: disciplineId }),
  addElective: (courseId, itemId, disciplineId) => request('POST',
    `/api/plan/items/${itemId}/electives`, { course_id: courseId, discipline_id: disciplineId }),
  removeElective: (courseId, itemId) => request('DELETE',
    `/api/plan/items/${itemId}?${q({ course_id: courseId })}`),
  searchDisciplines: (query) => request('GET', `/api/disciplines?${q({ q: query })}`),
  importPending: (courseId, file) => {
    const form = new FormData();
    form.append('course_id', courseId);
    form.append('file', file);
    return request('POST', '/api/plan/import', form);
  },

  catalog: (courseId) => request('GET', `/api/catalog?${q({ course_id: courseId })}`),
  select: (courseId, disciplineId, sectionId) => request('PUT', '/api/catalog/selections',
    { course_id: courseId, discipline_id: disciplineId, section_id: sectionId }),

  review: (courseId) => request('GET', `/api/enrollment/review?${q({ course_id: courseId })}`),
  confirm: (courseId) => request('POST', '/api/enrollment/confirm', { course_id: courseId }),
  enrollments: () => request('GET', '/api/enrollments'),
  cancelEnrollment: (id) => request('DELETE', `/api/enrollments/${id}`),

  savedPlans: (courseId) => request('GET', `/api/saved-plans?${q({ course_id: courseId })}`),
  savePlan: (courseId, name) => request('POST', '/api/saved-plans', { course_id: courseId, name }),
  savedPlan: (id) => request('GET', `/api/saved-plans/${id}`),
  renamePlan: (id, name) => request('PATCH', `/api/saved-plans/${id}`, { name }),
  deletePlan: (id) => request('DELETE', `/api/saved-plans/${id}`),
  restorePlan: (id) => request('POST', `/api/saved-plans/${id}/restore`),

  admin: {
    terms: () => request('GET', '/api/admin/terms'),
    disciplines: () => request('GET', '/api/admin/disciplines'),
    departments: (term) => request('GET', `/api/admin/departments?${q({ term })}`),
    sections: (term, { query = '', depts = [], day = '' } = {}) =>
      request('GET', `/api/admin/sections?${q({ term, q: query, dept: depts.join(','), day })}`),
    create: (data) => request('POST', '/api/admin/sections', data),
    update: (id, data) => request('PUT', `/api/admin/sections/${id}`, data),
    demand: (term, { query = '', depts = [] } = {}) =>
      request('GET', `/api/admin/demand?${q({ term, q: query, dept: depts.join(',') })}`),
  },
};

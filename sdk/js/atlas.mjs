// OpenK12 Atlas read-only client, for browsers and Node 18+.
const DEFAULT_URL = 'https://k12.chaoneng.net/api/v1/';

function segment(value) {
  if (typeof value !== 'string' || !/^[\w-]+$/.test(value)) {
    throw new TypeError('请输入有效的编号或学科代号。');
  }
  return value;
}

export class AtlasHTTPError extends Error {
  constructor(response, url) {
    super(`HTTP ${response.status} · ${url}`);
    this.name = 'AtlasHTTPError';
    this.status = response.status;
  }
}

export class Atlas {
  #base;
  #searchIndex;

  constructor(baseURL = DEFAULT_URL) {
    const url = new URL(baseURL);
    if (!['https:', 'http:'].includes(url.protocol) || url.search || url.hash) {
      throw new TypeError('接口地址应是一个 HTTP 或 HTTPS 目录。');
    }
    this.#base = url.href.replace(/\/+$/, '') + '/';
  }

  async #get(path, format = 'json') {
    const url = this.#base + path;
    const res = await fetch(url, {credentials:'omit'});
    if (!res.ok) throw new AtlasHTTPError(res, url);
    return format === 'bytes' ? new Uint8Array(await res.arrayBuffer()) : res.json();
  }

  index() { return this.#get('index.json'); }
  capability(id) { return this.#get('capabilities/' + segment(id) + '.json'); }
  subject(slug) { return this.#get('subjects/' + segment(slug) + '.json'); }
  grade(year) {
    if (!Number.isInteger(year) || year < 1 || year > 12) throw new RangeError('年级范围是 1 至 12。');
    return this.#get('grades/' + year + '.json');
  }
  path(id) { return this.#get('paths/' + segment(id) + '.json'); }
  monitoring() { return this.#get('monitoring.json'); }
  lessons() { return this.#get('lessons/index.json'); }
  volume(bookId) { return this.#get('lessons/' + segment(bookId) + '.json'); }
  tables() { return this.#get('download/tables/index.json'); }
  table(slug, format) {
    if (!['csv','xlsx'].includes(format)) throw new TypeError('表格格式可选 csv 或 xlsx。');
    return this.#get('download/tables/' + segment(slug) + '.' + format, 'bytes');
  }
  manifest() { return this.#get('download/manifest.json'); }

  download(filename) {
    if (typeof filename !== 'string' || !/^(?:capabilities\/)?[\w-]+\.(?:jsonl?|zip)$/.test(filename)) {
      throw new TypeError('请输入下载目录中的文件名。');
    }
    return this.#get('download/' + filename, 'bytes');
  }

  async search(query, limit = 20) {
    if (typeof query !== 'string' || !Number.isInteger(limit) || limit < 1) {
      throw new TypeError('搜索词应为文字，条数应为正整数。');
    }
    const needle = query.trim().toLowerCase();
    if (!needle) return [];
    if (!this.#searchIndex) {
      this.#searchIndex = this.#get('search.json').catch(error => {
        this.#searchIndex = undefined;
        throw error;
      });
    }
    const {fields, rows} = await this.#searchIndex;
    const hits = [];
    for (const row of rows) {
      const hit = Object.fromEntries(fields.map((name, i) => [name, row[i]]));
      if (hit.deprecated || ![hit.id, hit.subject, hit.statement, hit.terms].some(
        value => String(value ?? '').toLowerCase().includes(needle))) continue;
      hits.push(hit);
      if (hits.length === limit) break;
    }
    return hits;
  }
}

/* 木作周末（虚构品牌）· 报名记录与口径
 *
 * 报名记录存在哪里：
 *   1. 优先 localStorage，键名 woodshop.enrollments.v1（JSON 数组）；
 *   2. localStorage 不可用时退到 window.name（前缀 woodshop:），同标签页内跨页保留。
 * 两种方式都是「浏览器本地」，没有后端；换浏览器或清空站点数据后记录随之消失。
 *
 * 余位与学费只在这里算一次，四页共用：
 *   余位 = seats - enrolled - 本地已报该班期的人数
 *   早鸟（周末班且 early_bird=1）学费 = floor((price_cents × 85 + 50) / 100)，即 85% 四舍五入到分
 */
(function (global) {
  'use strict';

  var KEY = 'woodshop.enrollments.v1';
  var NAME_PREFIX = 'woodshop:';
  var LEVELS = ['零基础', '做过简单手工', '有木工基础'];
  var NAME_MIN = 2;
  var NAME_MAX = 20;
  var PHONE_RE = /^1[3-9]\d{9}$/;
  var backendName = null;

  function rows() {
    return (global.WOODSHOP_DATA && global.WOODSHOP_DATA.rows) || [];
  }

  function findRow(courseId, session) {
    var list = rows();
    for (var i = 0; i < list.length; i++) {
      if (list[i].course_id === courseId && list[i].session === session) {
        return list[i];
      }
    }
    return null;
  }

  function backend() {
    if (backendName) return backendName;
    try {
      global.localStorage.setItem(KEY + '.probe', '1');
      var ok = global.localStorage.getItem(KEY + '.probe') === '1';
      global.localStorage.removeItem(KEY + '.probe');
      backendName = ok ? 'localStorage' : 'window.name';
    } catch (e) {
      backendName = 'window.name';
    }
    return backendName;
  }

  function readRaw() {
    if (backend() === 'localStorage') {
      try {
        return global.localStorage.getItem(KEY) || '';
      } catch (e) {
        return '';
      }
    }
    var name = '';
    try {
      name = global.name || '';
    } catch (e) {
      name = '';
    }
    return name.indexOf(NAME_PREFIX) === 0 ? name.slice(NAME_PREFIX.length) : '';
  }

  function writeRaw(text) {
    if (backend() === 'localStorage') {
      try {
        global.localStorage.setItem(KEY, text);
        return true;
      } catch (e) {
        /* 写入失败时退到 window.name */
      }
    }
    try {
      global.name = NAME_PREFIX + text;
      return true;
    } catch (e) {
      return false;
    }
  }

  function isRecord(item) {
    return (
      item &&
      typeof item === 'object' &&
      typeof item.course_id === 'string' &&
      typeof item.session === 'string' &&
      typeof item.name === 'string' &&
      typeof item.phone === 'string'
    );
  }

  function list() {
    var raw = readRaw();
    if (!raw) return [];
    try {
      var parsed = JSON.parse(raw);
      return Array.isArray(parsed) ? parsed.filter(isRecord) : [];
    } catch (e) {
      return [];
    }
  }

  function count() {
    return list().length;
  }

  function countFor(courseId, session) {
    var all = list();
    var n = 0;
    for (var i = 0; i < all.length; i++) {
      if (all[i].course_id === courseId && all[i].session === session) n++;
    }
    return n;
  }

  function remaining(row) {
    if (!row) return 0;
    var left = row.seats - row.enrolled - countFor(row.course_id, row.session);
    return left > 0 ? left : 0;
  }

  function isEarlyBird(row) {
    return !!row && row.session === '周末班' && row.early_bird === 1;
  }

  function priceOf(row) {
    if (!row) return 0;
    if (isEarlyBird(row)) return Math.floor((row.price_cents * 85 + 50) / 100);
    return row.price_cents;
  }

  function yuan(cents) {
    return '¥' + (cents / 100).toFixed(2);
  }

  function pad2(n) {
    return (n < 10 ? '0' : '') + n;
  }

  function nowText() {
    var d = new Date();
    return (
      d.getFullYear() +
      '-' +
      pad2(d.getMonth() + 1) +
      '-' +
      pad2(d.getDate()) +
      ' ' +
      pad2(d.getHours()) +
      ':' +
      pad2(d.getMinutes())
    );
  }

  function validate(input) {
    var errors = {};
    var name = String(input.name == null ? '' : input.name).trim();
    var phone = String(input.phone == null ? '' : input.phone).trim();
    var courseId = String(input.courseId == null ? '' : input.courseId);
    var session = String(input.session == null ? '' : input.session);
    var level = String(input.level == null ? '' : input.level);
    var row = courseId && session ? findRow(courseId, session) : null;

    if (name.length < NAME_MIN || name.length > NAME_MAX || /[0-9\uFF10-\uFF19]/.test(name)) {
      errors.name = '请填写姓名：2–20 个字符，不含数字';
    }
    if (!PHONE_RE.test(phone)) {
      errors.phone = '请填写 11 位手机号（以 1 开头）';
    }
    if (!row) {
      errors.session = '请选择班期';
    }
    if (LEVELS.indexOf(level) === -1) {
      errors.level = '请选择基础程度';
    }
    return { errors: errors, name: name, phone: phone, courseId: courseId, session: session, level: level, row: row };
  }

  function add(input) {
    var checked = validate(input || {});
    if (Object.keys(checked.errors).length) {
      return { ok: false, code: 'INVALID', errors: checked.errors };
    }
    var row = checked.row;
    var all = list();
    // 先判重复：已经报过名的手机号再提交，按重复报名处理（即使这个班期刚好报满）
    for (var i = 0; i < all.length; i++) {
      if (
        all[i].phone === checked.phone &&
        all[i].course_id === checked.courseId &&
        all[i].session === checked.session
      ) {
        return { ok: false, code: 'DUPLICATE', message: '该手机号已报名本班期，请勿重复报名' };
      }
    }
    if (remaining(row) <= 0) {
      return { ok: false, code: 'SOLD_OUT', message: '该班期已售罄，请选择其它班期' };
    }
    var record = {
      id: 'E' + (all.length + 1),
      course_id: checked.courseId,
      title: row.title,
      track: row.track,
      session: checked.session,
      start_date: row.start_date,
      price_cents: priceOf(row),
      name: checked.name,
      phone: checked.phone,
      level: checked.level,
      created_at: nowText()
    };
    all.push(record);
    writeRaw(JSON.stringify(all));
    return { ok: true, record: record };
  }

  function renderBadge() {
    var doc = global.document;
    if (!doc) return;
    var el = doc.getElementById('enroll-count');
    if (el) el.textContent = String(count());
  }

  global.WoodshopStore = {
    KEY: KEY,
    LEVELS: LEVELS,
    list: list,
    count: count,
    countFor: countFor,
    remaining: remaining,
    isEarlyBird: isEarlyBird,
    priceOf: priceOf,
    yuan: yuan,
    add: add,
    renderBadge: renderBadge,
    storageBackend: backend
  };
})(window);

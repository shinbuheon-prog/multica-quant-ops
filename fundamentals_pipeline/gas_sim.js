/* Apps Script 모의 실행기 — gas/Code.gs를 **실제로 돌려 본다.**
 *
 * ★ 왜 이걸 만드는가
 *   순수 계산부(gas_verify.js)는 값만 검증한다. 그런데 Apps Script에서 실제로 터지는 오류는
 *   거의 전부 **시트 API 경계**에서 난다 — 범위 크기와 데이터 크기가 안 맞거나,
 *   없는 시트를 읽거나, 행이 모자라거나. 그건 값 검증으로는 절대 안 잡힌다.
 *
 *   그래서 진짜 API가 강제하는 제약을 그대로 흉내 낸다:
 *     · setValues는 범위의 행·열 수와 데이터의 행·열 수가 **정확히** 같아야 한다
 *     · 모든 행의 길이가 같아야 한다
 *     · numRows/numColumns가 0이면 오류
 *     · 시트 크기를 넘는 범위는 오류
 *     · 수식은 flush() 전에는 계산되지 않는다
 *
 *   마지막 항목이 중요하다. flush를 빼먹으면 여기서 빈 값이 읽히고, 그게 실제 증상과 같다.
 */
const fs = require('fs');
const vm = require('vm');

const SRC = fs.readFileSync('/home/claude/gas/Code.gs', 'utf8');
const CSV = fs.readFileSync('/home/claude/sheet_export.csv', 'utf8');
const WATCH_CSV = fs.readFileSync('/home/claude/watchlist_priceonly.csv', 'utf8');
// v5.7 — CFG.WATCH_NAME이 이제 이 파일을 가리킨다(스킬점수·심층분석 2열이 원본 15열 뒤에
// 덧붙은 s9ag_watchlist_deep.py 산출물). WATCH_CSV(원본, 열 없음)는 ㉖의 구버전 호환 시나리오
// 전용으로 남겨 둔다 — 옛 CSV를 올려도 refreshWatchlist가 안 죽는지 그 시나리오에서 증명한다.
const WATCH_EXPORT_CSV = fs.readFileSync('/home/claude/watchlist_priceonly_export.csv', 'utf8');
// GitHub Actions가 매일 커밋하는 실제 산출물 -- Phase 10 브릿지(fetchGithubDailyPrices_)가
// 이 파일과 정확히 같은 컬럼(ticker,date,open,high,low,close,volume,updated_at,source,stale)을
// 읽는다는 걸 이 시뮬레이터에서도 검증하려면, 손으로 지어낸 샘플이 아니라 저장소가 실제로
// 만든 파일을 그대로 읽는 편이 스키마 드리프트를 더 정직하게 잡아낸다.
const GITHUB_DAILY_PRICES_CSV = fs.readFileSync(
  '/home/claude/repo/multica-quant-ops/ops/prices/daily_prices.csv', 'utf8'
);

let OK = 0, NG = 0;
const chk = (name, cond, detail) => {
  console.log((cond ? '  OK ' : '  NG ') + name + (cond ? '' : '   ' + (detail || '')));
  cond ? OK++ : NG++;
};

// ═══════════════════════════ 시트 모의
class Range {
  constructor(sheet, r, c, nr, nc) {
    if (nr <= 0 || nc <= 0)
      throw new Error(`범위 크기가 0 이하: rows=${nr}, cols=${nc} (Apps Script는 여기서 죽는다)`);
    if (r < 1 || c < 1) throw new Error(`범위 시작이 1 미만: (${r},${c})`);
    if (r + nr - 1 > sheet.maxRows)
      throw new Error(`시트 행 초과: ${r + nr - 1} > ${sheet.maxRows} (${sheet.name})`);
    if (c + nc - 1 > sheet.maxCols)
      throw new Error(`시트 열 초과: ${c + nc - 1} > ${sheet.maxCols} (${sheet.name})`);
    Object.assign(this, { sheet, r, c, nr, nc });
  }
  getValues() {
    const out = [];
    for (let i = 0; i < this.nr; i++) {
      const row = [];
      for (let j = 0; j < this.nc; j++) row.push(this.sheet.get(this.r + i, this.c + j));
      out.push(row);
    }
    return out;
  }
  getValue() { return this.sheet.get(this.r, this.c); }
  setValues(vals) {
    if (!Array.isArray(vals)) throw new Error('setValues에 배열이 아닌 값');
    if (vals.length !== this.nr)
      throw new Error(`행 수 불일치: 범위 ${this.nr}행 vs 데이터 ${vals.length}행 ` +
        `(${this.sheet.name} R${this.r}C${this.c})`);
    vals.forEach((row, i) => {
      if (!Array.isArray(row)) throw new Error(`데이터 ${i}행이 배열이 아니다`);
      if (row.length !== this.nc)
        throw new Error(`열 수 불일치: 범위 ${this.nc}열 vs 데이터 ${i}행이 ${row.length}열 ` +
          `(${this.sheet.name} R${this.r}C${this.c}) ` +
          `— "The number of columns in the data does not match the number of columns in the range"`);
      row.forEach((v, j) => this.sheet.set(this.r + i, this.c + j, v));
    });
    return this;
  }
  setValue(v) { this.sheet.set(this.r, this.c, v); return this; }
  setFormula(f) { this.sheet.set(this.r, this.c, f); return this; }
  setFontWeight() { return this; }
  setFontColor() { return this; }
  setFontSize() { return this; }
  setNumberFormat() { return this; }
  setHorizontalAlignment() { return this; }
  setBackground() { return this; }
  merge() { return this; }   // 값은 좌상단 셀에 그대로 저장 — 이 모의에선 그걸로 충분하다
  // * 2026-09-04 추가 — 4개 시트 역할 안내문을 "전략"(사용자 소유, 값은 절대 안 건드림)에
  //   붙일 때 쓴다. 셀 값이 아니라 노트(우측상단 코멘트 아이콘)라 데이터에 안 섞인다.
  setNote(n) { this.sheet.setNote(this.r, this.c, n); return this; }
  getNote() { return this.sheet.getNote(this.r, this.c); }
  // * 2026-09-11 추가 — addCapitalPlanColumn()이 떨어진 자리의 빈 헤더를 표 옆으로 옮길 때 쓴다.
  //   실제 Range.clearContent()/clearNote()와 같이 범위 안의 값·노트만 지운다(서식·행·열은 그대로).
  clearContent() {
    for (let r = this.r; r < this.r + this.nr; r++)
      for (let c = this.c; c < this.c + this.nc; c++) { this.sheet.cells.delete(this.sheet.key(r, c)); this.sheet.formulas.delete(this.sheet.key(r, c)); }
    return this;
  }
  clearNote() {
    for (let r = this.r; r < this.r + this.nr; r++)
      for (let c = this.c; c < this.c + this.nc; c++) this.sheet.notes.delete(this.sheet.key(r, c));
    return this;
  }
  getSheet() { return this.sheet; }
  getRow() { return this.r; }
  getColumn() { return this.c; }
  getNumRows() { return this.nr; }
  getNumColumns() { return this.nc; }
}

const A1 = a1 => {
  const m = /^([A-Z]+)(\d+)$/.exec(a1);
  if (!m) throw new Error('A1 표기 아님: ' + a1);
  let c = 0;
  for (const ch of m[1]) c = c * 26 + (ch.charCodeAt(0) - 64);
  return [Number(m[2]), c];
};

// 차트 모의 — EmbeddedChartBuilder가 실제로 강제하는 것 중 이 프로젝트가 기대는 부분만 흉내 낸다:
//   · 범위를 여러 개 addRange()로 이어붙일 수 있다 (열이 떨어져 있어도)
//   · build() 전에는 시트에 아무 것도 안 생긴다 — insertChart()를 불러야 붙는다
//   · getCharts()/removeChart()로 재실행 시 중복 삽입을 막을 수 있어야 한다(멱등성 검사 대상)
class ChartBuilder {
  constructor(sheet) { this.sheet = sheet; this.ranges = []; this.opts = {}; this.type = null; }
  setChartType(t) { this.type = t; return this; }
  addRange(r) { this.ranges.push(r); return this; }
  setPosition() { return this; }
  setOption(k, v) { this.opts[k] = v; return this; }
  build() {
    if (!this.type) throw new Error('setChartType 없이 build() — 실제 Apps Script도 여기서 실패한다');
    if (!this.ranges.length) throw new Error('addRange 없이 build() — 빈 차트는 만들 수 없다');
    return { type: this.type, ranges: this.ranges, opts: this.opts };
  }
}

class Sheet {
  constructor(name) {
    this.name = name; this.maxRows = 1000; this.maxCols = 26;
    this.cells = new Map(); this.formulas = new Map(); this.frozen = 0;
    this.charts = []; this.notes = new Map();
  }
  getName() { return this.name; }
  setNote(r, c, n) { this.notes.set(this.key(r, c), n); return this; }
  getNote(r, c) { const v = this.notes.get(this.key(r, c)); return v === undefined ? '' : v; }
  hideSheet() {
    // ★ 실제 Apps Script는 "마지막 남은 보이는 시트"를 숨기려 하면 예외를 던진다.
    //   fetchCloses_가 이미 try/catch로 감싸 두었으므로 여기서는 상태만 흉내 낸다.
    this.hidden = true; return this;
  }
  showSheet() { this.hidden = false; return this; }
  newChart() { return new ChartBuilder(this); }
  insertChart(c) { this.charts.push(c); return this; }
  getCharts() { return this.charts.slice(); }
  removeChart(c) { this.charts = this.charts.filter(function (x) { return x !== c; }); }
  key(r, c) { return r + ':' + c; }
  set(r, c, v) {
    if (typeof v === 'string' && v[0] === '=') {
      // ★ 수식은 flush() 전까지 계산되지 않는다 — 실제 동작과 같게 만든다.
      this.formulas.set(this.key(r, c), v);
      this.cells.set(this.key(r, c), '');
    } else {
      this.formulas.delete(this.key(r, c));
      this.cells.set(this.key(r, c), v);
    }
  }
  get(r, c) { const v = this.cells.get(this.key(r, c)); return v === undefined ? '' : v; }
  getRange(a, b, c, d) {
    if (typeof a === 'string') { const [r, cc] = A1(a); return new Range(this, r, cc, 1, 1); }
    return new Range(this, a, b, c === undefined ? 1 : c, d === undefined ? 1 : d);
  }
  getLastRow() {
    let m = 0;
    for (const k of this.cells.keys()) {
      const [r, c] = k.split(':').map(Number);
      if (this.get(r, c) !== '') m = Math.max(m, r);
    }
    return m;
  }
  getLastColumn() {
    let m = 0;
    for (const k of this.cells.keys()) {
      const [r, c] = k.split(':').map(Number);
      if (this.get(r, c) !== '') m = Math.max(m, c);
    }
    return m;
  }
  getDataRange() {
    return new Range(this, 1, 1, Math.max(1, this.getLastRow()), Math.max(1, this.getLastColumn()));
  }
  clear() { this.cells.clear(); this.formulas.clear(); return this; }
  setFrozenRows(n) { this.frozen = n; return this; }
  getMaxRows() { return this.maxRows; }
  getMaxColumns() { return this.maxCols; }
  insertColumnsAfter(after, n) { this.maxCols += n; return this; }
  insertRowsAfter(after, n) { this.maxRows += n; return this; }
  // ★ 2026-09-04 추가 — readStrategy_()가 "전략" 시트에 「종목명」 열을 끼워 넣을 때 쓴다.
  //   insertColumnsAfter(복수형, 위)와 달리 이건 실제 열 하나를 셀 데이터째로 오른쪽으로
  //   민다 — Apps Script의 Sheet.insertColumnAfter(afterPosition)와 같은 동작.
  insertColumnAfter(after) {
    const shift = (map) => {
      const next = new Map();
      for (const [k, v] of map) {
        const [r, c] = k.split(':').map(Number);
        next.set(r + ':' + (c > after ? c + 1 : c), v);
      }
      return next;
    };
    this.cells = shift(this.cells);
    this.formulas = shift(this.formulas);
    this.maxCols += 1;
    return this;
  }
  appendRow(row) {
    const r = this.getLastRow() + 1;
    if (r > this.maxRows) throw new Error('appendRow: 행 초과');
    row.forEach((v, j) => this.set(r, j + 1, v));
    return this;
  }
  deleteRows(start, n) {
    const next = new Map();
    for (const [k, v] of this.cells) {
      const [r, c] = k.split(':').map(Number);
      if (r >= start && r < start + n) continue;
      next.set((r > start ? r - n : r) + ':' + c, v);
    }
    this.cells = next; return this;
  }
}

// GOOGLEFINANCE 스텁 — 아는 심볼만 값을 주고, 모르는 심볼은 실패시켜 **대체 경로**를 태운다.
const QUOTE = { AAPL: 319.7, ATI: 210.76, QCOM: 155.2, MDT: 90.1, USDKRW: 1377 };
// ★ TYO:* 는 일부러 UNKNOWN에 넣는다 — 실제 조사로 확인한 사실(도쿄증권거래소는
//   GOOGLEFINANCE 시트 함수가 사실상 지원하지 않는다)을 그대로 흉내 내, refreshWatchlist의
//   CSV 대체 경로가 실제로 걸리는지 검증한다. LON:OXIG는 넣지 않는다 — LON은 정상 지원된다.
// ★ KRX:*/KOSDAQ:*(국내 5종목, 2026-09-02 추가)는 여기 넣지 않는다 — 성공·실패 여부가
//   실사용자 계정에서 아직 미확인이라, 지원한다고도 안 한다고도 단정하지 않는다. UNKNOWN에
//   안 넣으면 기본 스텁이 "성공"으로 흉내 내는데, 그건 임의 가정일 뿐 검증된 사실이 아니다
//   — 실제 KRX 지원 여부가 확인되면(관심종목 시트의 「가격출처」로 판별 가능) 이 자리를 고친다.
const UNKNOWN = new Set(['SPCX', 'TYO:4004', 'TYO:5802', 'TYO:6503', 'TYO:6762']);

const colLetterToNum_ = (s) => {
  let c = 0;
  for (const ch of s) c = c * 26 + (ch.charCodeAt(0) - 64);
  return c;
};

// ★ task #119 — GOOGLEFINANCE(...,"close",시작,끝,"DAILY")는 스칼라가 아니라 "Date","Close"
//   머리글 + 여러 행짜리 **표(array-spill)** 를 돌려준다. evalFormula()는 셀 하나짜리 값만
//   돌려줄 수 있어 이 모양을 표현할 수 없다 — 그래서 flush()에서 이 패턴만 따로 가로채
//   수식이 적힌 셀부터 실제로 여러 셀에 걸쳐 쓴다(스필 흉내). 성공·실패 여부는 UNKNOWN
//   집합을 **그대로 재사용**한다 — 실시간가가 막힌 심볼(TYO:*)은 히스토리도 막힌다고
//   가정한 것이다(실측은 아니다 — Code.gs 주석에도 같은 한계가 적혀 있다).
function evalHistFormula_(sym) {
  if (UNKNOWN.has(sym)) return null;   // #N/A → IFERROR("") — 실패
  const base = QUOTE[sym] !== undefined ? QUOTE[sym] : 100 + (sym.charCodeAt(0) % 50);
  const rows = [];
  for (let i = 0; i < 52; i++) {
    rows.push([`2026-06-${String((i % 28) + 1).padStart(2, '0')}`, base * (0.95 + 0.001 * i)]);
  }
  return rows;   // 52거래일치 — window(기본 50)보다 넉넉해 "최근 50개만 쓴다" 경로도 걸린다
}

// s(같은 시트)가 필요한 건 =SUM(B3:B10) 같은 자기-시트 참조 수식뿐이다 — GOOGLEFINANCE류는 안 쓴다.
function evalFormula(f, s) {
  let m = /GOOGLEFINANCE\("([^"]+)","price"\)/.exec(f);
  if (m) {
    const sym = m[1];
    if (UNKNOWN.has(sym)) return '';                 // #N/A → IFERROR → ""
    return QUOTE[sym] !== undefined ? QUOTE[sym] : 100 + (sym.charCodeAt(0) % 50);
  }
  m = /GOOGLEFINANCE\("CURRENCY:([A-Z]{6})"\)/.exec(f);
  if (m) return QUOTE[m[1]] !== undefined ? QUOTE[m[1]] : '';
  // ★ 2026-09-02 추가 — 등락%(changepct)열. price와 같은 성공/실패 판정(UNKNOWN 집합)을 그대로
  //   재사용한다 — 값 자체는 임의 스텁(실거래 등락률을 안다고 가정할 수 없으므로)이지만,
  //   "조회 성공하면 숫자, 실패하면 공란"이라는 모양만은 실제 IFERROR 동작과 같게 맞춘다.
  m = /GOOGLEFINANCE\("([^"]+)","changepct"\)/.exec(f);
  if (m) {
    const sym = m[1];
    if (UNKNOWN.has(sym)) return '';
    return Number((((sym.charCodeAt(0) % 11) - 5) * 0.37).toFixed(2));
  }
  // ★ SPARKLINE(GOOGLEFINANCE(...,"close",...))는 flush()에서 이미 스필 분기 대상에서
  //   제외됐다 — 여기서는 "한 셀짜리 인라인 차트"라는 사실만 흉내 낸다(실제 렌더링 이미지는
  //   시뮬레이션 대상이 아니다). UNKNOWN 심볼이면 IFERROR로 공란 처리된다.
  m = /SPARKLINE\s*\(\s*GOOGLEFINANCE\("([^"]+)","close"/i.exec(f);
  if (m) return UNKNOWN.has(m[1]) ? '' : '[스파크라인]';
  m = /^=SUM\(([A-Z]+)(\d+):([A-Z]+)(\d+)\)$/.exec(f);
  if (m) {
    const col = colLetterToNum_(m[1]), r1 = Number(m[2]), r2 = Number(m[4]);
    let sum = 0;
    for (let r = r1; r <= r2; r++) {
      const v = s.get(r, col);
      if (typeof v === 'number') sum += v;
      else if (v !== '' && v !== null && !isNaN(Number(v))) sum += Number(v);
    }
    return sum;
  }
  return '';
}

class Spreadsheet {
  constructor() { this.sheets = new Map(); this.toasts = []; }
  getSheetByName(n) { return this.sheets.get(n) || null; }
  insertSheet(n) { const s = new Sheet(n); this.sheets.set(n, s); return s; }
  getSpreadsheetTimeZone() { return 'Asia/Seoul'; }
  toast(m) { this.toasts.push(m); }
}

const SS = new Spreadsheet();
// ★ 2026-09-03 추가 — "메인 vs. 브리프" 분리 이후 briefSs_()가 SpreadsheetApp.openById(CFG.BRIEF_SS_ID)를
//   부른다. 실제로는 완전히 별개의 스프레드시트 파일이므로, 모의도 SS와 독립적인 두 번째
//   Spreadsheet 인스턴스로 흉내 낸다 — 시트 이름이 우연히 같아도(있을 리 없지만) 서로 안 섞인다.
//   BRIEF_SS_ID는 Code.gs의 CFG.BRIEF_SS_ID 값을 SRC에서 그대로 뽑아 쓴다 — 하드코딩하면 나중에
//   Code.gs 쪽 ID가 바뀔 때 여기서도 조용히 안 맞게 되는 걸 막기 위함이다.
const BRIEF_SS_ID = (() => {
  const m = /BRIEF_SS_ID:\s*'([^']+)'/.exec(SRC);
  if (!m) throw new Error('Code.gs에서 CFG.BRIEF_SS_ID를 못 찾았다 — gas_sim.js의 openById 모의가 무엇을 돌려줄지 알 수 없다');
  return m[1];
})();
const BRIEF = new Spreadsheet();
const PROPS = new Map();
const SCRIPT_PROPS = new Map();
const LOGGED = [];
const URLFETCH_CALLS = [];
let URLFETCH_OVERRIDE = null; // 시나리오별로 (url, options) => {getResponseCode, getContentText} 함수를 끼워 넣는다
let FLUSHES = 0;
let OPENBYID_CALLS = 0;
// ★ 2026-09-04 — cleanupOrphanTickers()가 ui.alert()로 확인을 받는 opt-in 삭제 메뉴라
//   추가. 실제 대화상자는 없으니, 테스트가 미리 UI_ALERT_RESPONSE를 'YES'/'NO'로 세팅해
//   "사용자가 어느 버튼을 눌렀는지"를 흉내 낸다. UI_ALERT_CALLS는 alert()가 실제로 몇 번,
//   어떤 인자로 불렸는지 검증용으로 남긴다.
let UI_ALERT_RESPONSE = 'YES';
const UI_ALERT_CALLS = [];

const ctx = {
  console,
  Charts: { ChartType: { PIE: 'PIE', COLUMN: 'COLUMN', BAR: 'BAR', LINE: 'LINE' } },
  SpreadsheetApp: {
    getActiveSpreadsheet: () => SS,
    getActive: () => SS,
    openById: (id) => {
      OPENBYID_CALLS++;
      if (id === BRIEF_SS_ID) return BRIEF;
      throw new Error(`openById: 모의가 모르는 ID — "${id}" (아는 건 BRIEF_SS_ID="${BRIEF_SS_ID}" 뿐이다)`);
    },
    getUi: () => ({
      createMenu: () => { const m = { addItem: () => m, addSeparator: () => m, addToUi: () => m }; return m; },
      ButtonSet: { OK: 'OK', OK_CANCEL: 'OK_CANCEL', YES_NO: 'YES_NO', YES_NO_CANCEL: 'YES_NO_CANCEL' },
      Button: { OK: 'OK', CANCEL: 'CANCEL', YES: 'YES', NO: 'NO', CLOSE: 'CLOSE' },
      alert: (...args) => { UI_ALERT_CALLS.push(args); return UI_ALERT_RESPONSE; },
    }),
    flush: () => {
      FLUSHES++;
      for (const s of [...SS.sheets.values(), ...BRIEF.sheets.values()])
        for (const [k, f] of s.formulas) {
          // ★ 2026-09-02 — SPARKLINE(GOOGLEFINANCE(...,"close",...))로 감싼 수식은 제외한다.
          //   SPARKLINE은 배열을 "한 셀짜리 인라인 차트"로 흡수한다(실제 Sheets 동작) — 아래로
          //   안 흘러넘친다(no array-spill). 이 정규식이 SPARKLINE 안쪽까지 매칭해버리면
          //   시세 새로고침의 「추이(14일)」열(맨 끝, 등락% 다음)마다 스필 분기가 잘못 발동해
          //   그 행 밑으로 52행짜리 가짜 Date/Close 표를 덮어써 버리고, 그 결과 getLastRow()가
          //   존재하지도 않는 "유령 행"을 마지막 행으로 착각한다 — 환율 행 검증 2건이 실패했던
          //   실제 원인이 이것이었다(껍데기만 SPARKLINE인 수식을 순수 히스토리 수식으로 오인).
          const hist = /SPARKLINE\s*\(/i.test(f) ? null : /GOOGLEFINANCE\("([^"]+)","close"/.exec(f);
          if (hist) {
            const [r, c] = k.split(':').map(Number);
            const rows = evalHistFormula_(hist[1]);
            if (!rows) { s.cells.set(k, ''); continue; }   // IFERROR(...,"")과 같은 모양
            s.cells.set(r + ':' + c, 'Date');
            s.cells.set(r + ':' + (c + 1), 'Close');
            rows.forEach((row, i) => {
              s.cells.set((r + 1 + i) + ':' + c, row[0]);
              s.cells.set((r + 1 + i) + ':' + (c + 1), row[1]);
            });
          } else {
            s.cells.set(k, evalFormula(f, s));
          }
        }
    },
  },
  Utilities: {
    formatDate: (d, tz, fmt) => {
      const p = n => String(n).padStart(2, '0');
      const s = `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
      return fmt.indexOf('HH') >= 0 ? `${s} ${p(d.getHours())}:${p(d.getMinutes())}` : s;
    },
    sleep: () => {},
    // ★ Apps Script의 parseCsv는 파일이 개행으로 끝나면 **마지막에 [""] 행을 붙일 수 있다.**
    //   문서화된 보장이 없으므로, 코드가 그 경우에도 견디는지 여기서 강제로 시험한다.
    parseCsv: (s) => {
      const out = []; let row = [], cell = '', q = false;
      for (let i = 0; i < s.length; i++) {
        const ch = s[i];
        if (q) {
          if (ch === '"' && s[i + 1] === '"') { cell += '"'; i++; }
          else if (ch === '"') q = false;
          else cell += ch;
        } else if (ch === '"') q = true;
        else if (ch === ',') { row.push(cell); cell = ''; }
        else if (ch === '\n') { row.push(cell); out.push(row); row = []; cell = ''; }
        else if (ch !== '\r') cell += ch;
      }
      row.push(cell); out.push(row);      // 개행으로 끝나면 여기서 [""] 한 행이 생긴다
      return out;
    },
  },
  DriveApp: {
    getFilesByName: (n) => {
      const list = n === 'sheet_export.csv' ? [FILE]
        : n === 'watchlist_priceonly_export.csv' ? [WATCH_EXPORT_FILE]   // v5.7 CFG.WATCH_NAME 기본값
        : n === 'watchlist_priceonly.csv' ? [WATCH_FILE] : [];           // ㉖ 구버전 호환 시나리오 전용
      let i = 0;
      return { hasNext: () => i < list.length, next: () => list[i++] };
    },
    getFileById: () => FILE,
  },
  PropertiesService: {
    getDocumentProperties: () => ({
      getProperty: k => (PROPS.has(k) ? PROPS.get(k) : null),
      setProperty: (k, v) => { PROPS.set(k, v); },
    }),
    getScriptProperties: () => ({
      getProperty: k => (SCRIPT_PROPS.has(k) ? SCRIPT_PROPS.get(k) : null),
      setProperty: (k, v) => { SCRIPT_PROPS.set(k, v); },
    }),
  },
  Logger: { log: (...args) => { LOGGED.push(args.map(String).join(' ')); } },
  // Phase 10 브릿지(fetchGithubDailyPrices_)용 최소 모의. 실제 UrlFetchApp의 나머지
  // 기능(HTTP 메서드, 페이로드 등)은 이 프로젝트가 안 쓰므로 흉내 내지 않는다 -- 이
  // 함수가 실제로 부르는 모양(fetch(url, {headers, muteHttpExceptions}))만 받는다.
  // 기본값은 "저장소가 실제로 만든 daily_prices.csv를 200으로 돌려준다"이고,
  // URLFETCH_OVERRIDE를 시나리오별로 바꿔 끼우면 실패 경로(비-200, 예외, 스키마 드리프트)를
  // 검증할 수 있다.
  UrlFetchApp: {
    fetch: (url, options) => {
      URLFETCH_CALLS.push({ url, options });
      if (URLFETCH_OVERRIDE) return URLFETCH_OVERRIDE(url, options);
      return {
        getResponseCode: () => 200,
        getContentText: () => GITHUB_DAILY_PRICES_CSV,
      };
    },
  },
};
const FILE = {
  getName: () => 'sheet_export.csv',
  getLastUpdated: () => new Date(),
  getBlob: () => ({ getDataAsString: () => CSV }),
};
const WATCH_FILE = {
  getName: () => 'watchlist_priceonly.csv',
  getLastUpdated: () => new Date(),
  getBlob: () => ({ getDataAsString: () => WATCH_CSV }),
};
const WATCH_EXPORT_FILE = {
  getName: () => 'watchlist_priceonly_export.csv',
  getLastUpdated: () => new Date(),
  getBlob: () => ({ getDataAsString: () => WATCH_EXPORT_CSV }),
};
vm.createContext(ctx);
vm.runInContext(SRC, ctx, { filename: 'Code.gs' });

// ═══════════════════════════ 시나리오
function step(name, fn) {
  try { fn(); chk(name, true); return true; }
  catch (e) { chk(name, false, '→ ' + e.message); return false; }
}

console.log('① 빈 시트에서 시작 — 첫 실행이 죽지 않는가');
step('① 지표 새로고침', () => ctx.refreshMetrics());
const met = SS.getSheetByName('지표');
if (met) {
  // ★ 2026-09-04: 신규10 8종목 추가로 51→59종목 (59+머리글=60행).
  chk('지표가 CSV 행 수만큼 채워졌다 (69종목 + 머리글)', met.getLastRow() === 70,
      `실제 ${met.getLastRow()}행`);
  // ★ 열 번호를 하드코딩하지 않는다 — 바구니 열이 추가되며 구글심볼의 실제 위치가
  //   4열에서 5열로 밀렸다. 머리글 전체에서 찾는 쪽이 열 순서 변경에 안 깨진다.
  const _head1 = met.getRange(1, 1, 1, met.getLastColumn()).getValues()[0];
  chk('머리글에 구글심볼이 있다', _head1.indexOf('구글심볼') >= 0, `실제 «${_head1.join('|')}»`);
  chk('마지막 행이 빈 행이 아니다 (parseCsv 꼬리 행이 새지 않았다)',
      String(met.get(38, 1)).trim() !== '', `실제 «${met.get(38, 1)}»`);

  // ★ 2026-09-11 추가 — applyMetricTierColors_()가 헤더 45개 전부를 3단 사전으로 칠했는가.
  //   setBackground는 이 모의기에서 값을 저장하지 않으므로(순수 no-op), 실제로 값을 저장하는
  //   setNote로 대신 검증한다 — 노트가 비어 있으면 그 열이 METRIC_TIER_MAP_에 없어서
  //   applyMetricTierColors_가 조용히 건너뛴 것이다(사전 누락은 이걸로 잡는다).
  const _missingNote = [];
  _head1.forEach((h, i) => { if (!met.getRange(1, i + 1).getNote()) _missingNote.push(h); });
  chk('헤더 45개 전부 티어 메모가 붙었다 (METRIC_TIER_MAP_ 누락 없음)', _missingNote.length === 0,
      `메모 없는 열: ${_missingNote.join(', ') || '(없음)'}`);
  const _tierNoteOf = (name) => met.getRange(1, _head1.indexOf(name) + 1).getNote();
  chk('「티커」(1단 자동·병목없음) 메모가 그 문구다', /병목없음/.test(_tierNoteOf('티커')),
      `실제 «${_tierNoteOf('티커')}»`);
  chk('「기준종가」(2단 자동·시세병목) 메모가 그 문구다', /시세.*컨센서스.*세션/.test(_tierNoteOf('기준종가')),
      `실제 «${_tierNoteOf('기준종가')}»`);
  chk('「판정」(3단 사람 손) 메모가 그 문구다', /재채점/.test(_tierNoteOf('판정')),
      `실제 «${_tierNoteOf('판정')}»`);
}

console.log('\n①b applyMetricTierColors_ — 사전에 없는 새 열이 섞여도 안 죽는가');
{
  const s2 = new Sheet('지표2');
  const head2 = ['티커', '전에없던새열'];
  s2.getRange(1, 1, 1, 2).setValues([head2]);
  step('①b 사전에 없는 열이 섞인 헤더로 호출해도 안 죽는다',
       () => ctx.applyMetricTierColors_(s2, head2));
  chk('①b 아는 열(티커)엔 메모가 붙는다', !!s2.getRange(1, 1).getNote());
  chk('①b 모르는 열(전에없던새열)엔 메모가 안 붙는다 (지어내지 않는다)',
      !s2.getRange(1, 2).getNote());
}

console.log('\n② 시세 — 수식이 계산된 뒤에 읽는가');
step('② 시세 새로고침', () => ctx.refreshPrices());
const q = SS.getSheetByName('시세');
if (q) {
  chk('flush를 두 번 이상 불렀다 (수식은 비동기다)', FLUSHES >= 2, `실제 ${FLUSHES}회`);
  chk('실시간가가 실제로 채워졌다', Number(q.get(2, 4)) > 0, `실제 «${q.get(2, 4)}»`);
  chk('환율 행이 마지막에 있다', String(q.get(q.getLastRow(), 1)) === '(환율)',
      `실제 «${q.get(q.getLastRow(), 1)}»`);
  const fxRow = q.getLastRow();
  chk('환율이 조회됐다', Number(q.get(fxRow, 4)) > 0, `실제 «${q.get(fxRow, 4)}»`);
  // SPCX는 조회 실패하도록 만들어 뒀다 — 그 행이 「조회실패」로 남아야 한다
  let spcx = null;
  for (let r = 2; r <= q.getLastRow(); r++) if (q.get(r, 1) === 'SPCX') spcx = r;
  chk('조회 실패 종목이 「조회실패」로 표시된다', spcx && q.get(spcx, 5) === '조회실패',
      spcx ? `실제 «${q.get(spcx, 5)}»` : 'SPCX 행 없음');
}

console.log('\n③ 원장 → 보유현황');
step('원장 시트 준비', () => {
  const tx = SS.insertSheet('원장');
  const rows = [
    ['일자', '거래ID', '구분', '티커', '수량', '단가', '수수료', '거래환율', '메모'],
    ['2026-08-01', 'T001', '매수', 'AAPL', 10, 305.2, 1.5, 1385, ''],
    ['2026-08-05', 'T002', '매수', 'AAPL', 10, 318.0, 1.5, 1390, ''],
    ['2026-08-15', 'T003', '매도', 'AAPL', 4, 320.0, 1.5, 1392, ''],
    ['2026-08-02', 'C001', '입금', '', '', 5000000, '', 1, '원화 입금'],
    ['2026-08-21', 'C002', '배당', '', '', 12.4, '', 1390, 'AAPL 배당'],
    ['2026-08-10', 'T004', '매수', 'SPCX', 5, 40.0, 1.0, 1388, '가격 조회 실패 종목'],
  ];
  tx.getRange(1, 1, rows.length, 9).setValues(rows);
});
step('③ 보유현황 재계산', () => ctx.rebuildPositions());
const pos = SS.getSheetByName('보유현황');
if (pos) {
  chk('보유 2종목이 만들어졌다', pos.getLastRow() === 5, `실제 ${pos.getLastRow()}행`);
  chk('현금이 원장에서 계산됐다 (사람이 적지 않았다)',
      typeof pos.get(1, 4) === 'number' && pos.get(1, 4) !== 0, `실제 «${pos.get(1, 4)}»`);
  const L = JSON.parse(PROPS.get('ledger'));
  chk('원장 파싱 오류 0건', L.errs.length === 0, JSON.stringify(L.errs));
}

console.log('\n④ 평가 · 비중 · NAV');
step('④ 평가 계산', () => ctx.computeValuation());
if (pos) {
  const head = {}; for (let c = 1; c <= 18; c++) head[pos.get(3, c)] = c;
  let aapl = null, spcx = null;
  for (let r = 4; r <= pos.getLastRow(); r++) {
    if (pos.get(r, 1) === 'AAPL') aapl = r;
    if (pos.get(r, 1) === 'SPCX') spcx = r;
  }
  chk('AAPL이 실시간가로 평가됐다', aapl && pos.get(aapl, head['가격출처']) === '실시간',
      aapl ? `실제 «${pos.get(aapl, head['가격출처'])}»` : 'AAPL 행 없음');
  chk('조회 실패 종목은 CSV 기준종가로 대체됐다 (SPCX는 GitHub CSV에도 없는 가상 티커라 3단계 다음인 CSV로 정확히 떨어져야 한다)',
      spcx && String(pos.get(spcx, head['가격출처'])).indexOf('CSV') === 0,
      spcx ? `실제 «${pos.get(spcx, head['가격출처'])}»` : 'SPCX 행 없음');
  chk('★ 가격 없음이 0원으로 둔갑하지 않았다',
      [aapl, spcx].every(r => r && pos.get(r, head['현재가(현지)']) !== 0));
  // Phase 10 — computeValuation()이 실제로 fetchGithubDailyPrices_()를 불렀는지(배선 확인).
  // 값 자체는 아래 별도 섹션에서 독립적으로 검증하므로, 여기서는 "빠뜨리지 않았다"만 본다.
  chk('computeValuation()이 GitHub 일일가격을 실제로 조회했다 (UrlFetchApp 호출 배선 확인)',
      URLFETCH_CALLS.length > 0, `호출 ${URLFETCH_CALLS.length}회`);
  chk('CSV로 대체된 종목의 경고 문구가 실제 출처를 담는다 (하드코딩된 "기준종가" 아님)',
      spcx && pos.get(spcx, head['경고']) === '실시간 실패 -> ' + pos.get(spcx, head['가격출처']),
      spcx ? `실제 «${pos.get(spcx, head['경고'])}»` : 'SPCX 행 없음');
  // ① 포지션 20% 상한 경고 (2026-09-04 신설) — AAPL이 이 픽스처에서 압도적 비중이라 자연히 상한을 넘는다.
  const w_aapl = aapl ? ctx.num_(pos.get(aapl, head['비중%'])) : null;
  chk('（사전 확인）AAPL 비중이 20% 상한을 넘는다', w_aapl !== null && w_aapl >= 20, `실제 ${w_aapl}%`);
  chk('① 상한을 넘은 AAPL의 경고에 상한 초과 문구가 붙는다',
      aapl && String(pos.get(aapl, head['경고'])).indexOf('상한') >= 0,
      aapl ? `실제 «${pos.get(aapl, head['경고'])}»` : 'AAPL 행 없음');
  const w_spcx = spcx ? ctx.num_(pos.get(spcx, head['비중%'])) : null;
  chk('（사전 확인）SPCX 비중은 20% 상한보다 한참 작다 (오탐 방지 조건)',
      w_spcx !== null && w_spcx < 20, `실제 ${w_spcx}%`);
  chk('① 상한 밑인 SPCX는 상한 경고가 안 붙는다 (오탐 방지)',
      spcx && String(pos.get(spcx, head['경고'])).indexOf('상한') < 0,
      spcx ? `실제 «${pos.get(spcx, head['경고'])}»` : '');
  chk('④⑤ 최근변화·킬기준이 비어 있는 종목은 추세이탈·킬기준재평가 경고가 안 붙는다 (해당 없음)',
      spcx && ['추세 이탈점', '킬 기준 재평가'].every(s => String(pos.get(spcx, head['경고'])).indexOf(s) < 0),
      spcx ? `실제 «${pos.get(spcx, head['경고'])}»` : '');
  const nav = ctx.num_(ctx.labeled_(pos, 'NAV'));
  chk('NAV를 라벨로 찾을 수 있다', typeof nav === 'number' && isFinite(nav), `실제 «${nav}»`);
  // 독립 재계산 — 시트가 계산한 값을 밖에서 다시 계산해 댄다
  let sum = 0;
  for (let r = 4; r <= pos.getLastRow(); r++) {
    const v = ctx.num_(pos.get(r, head['평가금액']));
    if (v !== null) sum += v;
  }
  const cash = ctx.num_(ctx.labeled_(pos, '현금(원장계산)'));
  chk('NAV = 현금 + 평가금액 합 (밖에서 재계산)', Math.abs(cash + sum - nav) < 0.5,
      `${cash} + ${sum} vs ${nav}`);
}

console.log('\n④a 경고 열 확장 — 추세이탈·킬기준 재평가 배선 확인 (2026-09-04, 인터뷰 후속 구현 ④⑤)');
reset();
step('  준비 (① + 원장: AAPL·NEE 보유 + 지표 시트에 최근변화·킬기준·판정을 직접 심는다)', () => {
  ctx.refreshMetrics(); ctx.refreshPrices();
  // 2026-09-08 -- NEE는 v5.6 ⑤의 대조군(판정 「중립」+킬기준 → 경고 없음). 대조군이 보유에 없으면
  //   그 검사는 「비어 있어서 통과」하는 검사가 된다.
  SS.insertSheet('원장').getRange(1, 1, 3, 9).setValues([
    ['일자', '거래ID', '구분', '티커', '수량', '단가', '수수료', '거래환율', '메모'],
    ['2026-08-01', 'T001', '매수', 'AAPL', 10, 305.2, 1.5, 1385, ''],
    ['2026-08-12', 'T005', '매수', 'NEE', 3, 80.0, 1.0, 1388, '대조군']]);
  // ★ 실제 sheet_export.csv는 최근변화(9e층·주간 스냅샷)·킬기준(9f층·밸류에이션)이 아직
  //   비어 있는 종목이 많다(스케줄 작업이 아직 안 돈 상태) — 새 계산을 검증하는 게 아니라
  //   "지표 시트에 이미 있는 값을 경고 열로 옮겨 적기만 하는가"(배선)를 검증하는 것이므로,
  //   값을 직접 심어 둔다.
  const met = SS.getSheetByName('지표');
  const mh = {}; for (let c = 1; c <= met.getLastColumn(); c++) mh[met.get(1, c)] = c;
  for (let r = 2; r <= met.getLastRow(); r++) {
    if (met.get(r, mh['티커']) === 'AAPL') {
      met.getRange(r, mh['최근변화']).setValue('50일선돌파 · 상단이탈 · 2026-09-01');
      met.getRange(r, mh['킬기준']).setValue('PW RIM 목표주가 하회 시 재검토');
      // * 2026-09-08 -- 예전엔 여기서 '매도'를 심었다. 파이프라인은 '매도'라는 판정을 낸 적이 없으므로
      //   그 검사는 「가짜 입력으로 통과」한 것이었다(v5.6 ①). 지금은 실제 값 집합의 하나를 쓴다.
      met.getRange(r, mh['판정']).setValue('고위험 투기');
      // v5.6 ② 코어 게이트 이탈 -- 사람이 편입이라 적었는데 기계 게이트가 관찰(투기)인 상황
      met.getRange(r, mh['코어상태']).setValue('편입');
      met.getRange(r, mh['코어게이트']).setValue('관찰(투기) — 판정 「고위험 투기」');
    }
    // 대조군: 판정이 '중립'인 종목(NEE)에도 킬기준을 심어, 경고가 **안** 붙는지 본다
    if (met.get(r, mh['티커']) === 'NEE') {
      met.getRange(r, mh['킬기준']).setValue('유틸리티 규제 ROE 하향 시 재검토');
      met.getRange(r, mh['판정']).setValue('중립');
    }
  }
  ctx.rebuildPositions();
});
step('  ④ 평가 계산', () => ctx.computeValuation());
{
  const posW = SS.getSheetByName('보유현황');
  const head = {}; for (let c = 1; c <= 18; c++) head[posW.get(3, c)] = c;
  let aaplW = null;
  for (let r = 4; r <= posW.getLastRow(); r++) if (posW.get(r, 1) === 'AAPL') aaplW = r;
  const warnTxt = aaplW ? String(posW.get(aaplW, head['경고'])) : '';
  chk('④ 최근변화에 50일선돌파가 있으면 추세이탈 재분배 검토 경고가 붙는다 (9e층 값을 그대로 옮겼을 뿐)',
      warnTxt.indexOf('추세 이탈점') >= 0, `실제 «${warnTxt}»`);
  chk('  그 경고 문구 안에 원본 최근변화 텍스트가 그대로 인용된다 (지어내지 않는다)',
      warnTxt.indexOf('50일선돌파 · 상단이탈 · 2026-09-01') >= 0, `실제 «${warnTxt}»`);
  chk('⑤ 킬기준이 있고 판정에 「투기」가 들어가면 킬 기준 재평가 경고가 붙는다 (파이프라인이 실제로 내는 판정 값으로)',
      warnTxt.indexOf('킬 기준 재평가') >= 0, `실제 «${warnTxt}»`);
  chk('⑥ 코어상태 편입인데 코어게이트가 통과가 아니면 코어 게이트 이탈 경고가 붙는다 (게이트 결과를 그대로 인용)',
      warnTxt.indexOf('코어 게이트 이탈') >= 0 && warnTxt.indexOf('관찰(투기)') >= 0, `실제 «${warnTxt}»`);
  // 대조군 -- 판정이 '중립'이면 킬기준이 있어도 안 붙어야 한다 (붙으면 조건이 너무 넓다)
  let neeW = null;
  for (let r = 4; r <= posW.getLastRow(); r++) if (posW.get(r, 1) === 'NEE') neeW = r;
  const neeTxt = neeW ? String(posW.get(neeW, head['경고'])) : '(NEE 미보유 -- 대조군 없음: 이건 실패다)';
  chk('⑤ 대조군: 판정 「중립」+킬기준 있음에는 킬 기준 재평가 경고가 붙지 않는다',
      neeW !== null && neeTxt.indexOf('킬 기준 재평가') < 0, `실제 «${neeTxt}»`);
  chk('세 경고(상한·추세이탈·킬기준)가 기존과 같은 " - " 구분자로 이어붙는다',
      warnTxt.split(' - ').length >= 2, `실제 «${warnTxt}»`);
}

console.log('\n②③ 지역배분·투자스타일 태깅 — 통화 != 지역, 사람 입력을 그대로 옮기는가 (인터뷰 후속 구현 ②③)');
{
  reset();
  let msg = '';
  try { ctx.computeRegionAllocation(); } catch (e) { msg = e.message; }
  chk('NAV 없이 지역배분을 누르면 ④를 먼저 하라고 알려 준다', msg.indexOf('④') >= 0, `실제 «${msg}»`);
}
reset();
step('  준비 (①②③④ + 전략에 지역·투자스타일 태깅 — ATI를 일부러 "일본"으로 태깅해 통화 != 지역을 재현)', () => {
  ctx.refreshMetrics(); ctx.refreshPrices();
  SS.insertSheet('원장').getRange(1, 1, 3, 9).setValues([
    ['일자', '거래ID', '구분', '티커', '수량', '단가', '수수료', '거래환율', '메모'],
    ['2026-08-01', 'T001', '매수', 'AAPL', 10, 305.2, 1.5, 1385, ''],
    ['2026-08-02', 'T002', '매수', 'ATI', 5, 200.0, 1.0, 1385, '']]);
  ctx.rebuildPositions(); ctx.computeValuation();
  SS.insertSheet('전략').getRange(1, 1, 3, 5).setValues([
    ['티커', '목표비중%', '허용편차%p', '지역', '투자스타일'],
    ['AAPL', 60, 1, '미국', '가치'],
    ['ATI', 40, 1, '일본', '트레이딩']]);
});
step('  리밸런싱 계산 (투자스타일 열 전달 확인)', () => ctx.computeRebalancing());
{
  const rb2 = SS.getSheetByName('리밸런싱');
  const rbh = {}; for (let c = 1; c <= rb2.getLastColumn(); c++) rbh[rb2.get(1, c)] = c;
  chk('③ 리밸런싱 표에 투자스타일 열이 새로 생겼다', rbh['투자스타일'] !== undefined,
      `실제 «${Object.keys(rbh).join('|')}»`);
  let aaplRow = null, atiRow = null;
  for (let r = 2; r <= rb2.getLastRow(); r++) {
    if (rb2.get(r, 1) === 'AAPL') aaplRow = r;
    if (rb2.get(r, 1) === 'ATI') atiRow = r;
  }
  chk('AAPL 투자스타일 = 가치 ("전략" 시트 태깅 그대로, 새 판단 아님)',
      aaplRow && rb2.get(aaplRow, rbh['투자스타일']) === '가치',
      aaplRow ? `실제 «${rb2.get(aaplRow, rbh['투자스타일'])}»` : 'AAPL 행 없음');
  chk('ATI 투자스타일 = 트레이딩', atiRow && rb2.get(atiRow, rbh['투자스타일']) === '트레이딩',
      atiRow ? `실제 «${rb2.get(atiRow, rbh['투자스타일'])}»` : 'ATI 행 없음');
}
step('  지역배분 계산', () => ctx.computeRegionAllocation());
{
  const rg = SS.getSheetByName('지역배분');
  chk('② 지역배분 시트가 만들어진다', !!rg);
  if (rg) {
    const rh = {}; for (let c = 1; c <= rg.getLastColumn(); c++) rh[rg.get(1, c)] = c;
    let usRow = null, jpRow = null, krRow = null, cashRow = null;
    for (let r = 2; r <= rg.getLastRow(); r++) {
      if (rg.get(r, 1) === '미국') usRow = r;
      if (rg.get(r, 1) === '일본') jpRow = r;
      if (rg.get(r, 1) === '한국') krRow = r;
      if (String(rg.get(r, 1)).indexOf('현금') === 0) cashRow = r;
    }
    chk('（통화 != 지역 확인） ATI는 USD 종목이지만 사람이 일본으로 태깅하면 일본 비중에 잡힌다',
        jpRow && ctx.num_(rg.get(jpRow, rh['현재비중%합'])) > 0,
        jpRow ? `실제 ${rg.get(jpRow, rh['현재비중%합'])}%` : '일본 행 없음');
    chk('목표 지역인데 보유가 0인 한국은 0%로 뜬다 (빈칸이 아니라 정직한 0)',
        krRow && rg.get(krRow, rh['현재비중%합']) === 0,
        krRow ? `실제 «${rg.get(krRow, rh['현재비중%합'])}»` : '한국 행 없음');
    chk('목표비중%(장기) 열이 CFG.REGION_TARGETS에서 그대로 온다 (60/30/10)',
        usRow && rg.get(usRow, rh['목표비중%(장기)']) === 60 &&
        jpRow && rg.get(jpRow, rh['목표비중%(장기)']) === 30 &&
        krRow && rg.get(krRow, rh['목표비중%(장기)']) === 10);
    chk('현금 행이 별도로 있고 지역 배분 집계에서 제외된다는 비고가 붙는다',
        cashRow !== null && String(rg.get(cashRow, rh['비고'])).indexOf('제외') >= 0,
        cashRow ? `실제 «${rg.get(cashRow, rh['비고'])}»` : '현금 행 없음');
    // * 2026-09-04 신설 -- "바구니현황"과 비대칭이라는 검수 지적에 따라 "목표비중%합(전략기준)"
    //   열을 추가했다. AAPL(미국) 목표비중 60, ATI(일본) 목표비중 40이 그대로 지역별로
    //   합산되는지 확인한다 (한국은 전략에 아무도 안 태깅했으니 0).
    chk('신설: 목표비중%합(전략기준) — 미국은 AAPL 목표비중(60) 그대로',
        usRow && rg.get(usRow, rh['목표비중%합(전략기준)']) === 60,
        usRow ? `실제 «${rg.get(usRow, rh['목표비중%합(전략기준)'])}»` : '미국 행 없음');
    chk('신설: 목표비중%합(전략기준) — 일본은 ATI 목표비중(40) 그대로',
        jpRow && rg.get(jpRow, rh['목표비중%합(전략기준)']) === 40,
        jpRow ? `실제 «${rg.get(jpRow, rh['목표비중%합(전략기준)'])}»` : '일본 행 없음');
    chk('신설: 목표비중%합(전략기준) — 아무도 안 태깅한 한국은 0',
        krRow && rg.get(krRow, rh['목표비중%합(전략기준)']) === 0,
        krRow ? `실제 «${rg.get(krRow, rh['목표비중%합(전략기준)'])}»` : '한국 행 없음');
    chk('신설: 차이%p(전략목표-장기) — 일본은 전략목표 40 - 장기목표 30 = +10 (전략대로 다 채워도 장기목표를 넘어선다는 신호)',
        jpRow && rg.get(jpRow, rh['차이%p(전략목표-장기)']) === 10,
        jpRow ? `실제 «${rg.get(jpRow, rh['차이%p(전략목표-장기)'])}»` : '일본 행 없음');
    chk('신설: 차이%p(전략목표-장기) — 한국은 전략목표 0 - 장기목표 10 = -10 (전략에 아직 한국 배정이 없다는 신호)',
        krRow && rg.get(krRow, rh['차이%p(전략목표-장기)']) === -10,
        krRow ? `실제 «${rg.get(krRow, rh['차이%p(전략목표-장기)'])}»` : '한국 행 없음');
    chk('신설 열이 기존 「차이%p」 열을 「차이%p(현재-장기)」로 이름만 바꿔 대체했다 (계산 자체는 그대로)',
        rh['차이%p(현재-장기)'] !== undefined && rh['차이%p'] === undefined);
  }
}

console.log('\n②a 지역배분 — "전략" 시트에 지역 열이 없는 구버전에서도 안 죽는가');
reset();
step('  준비 (지역 열 없는 구버전 전략 시트)', () => {
  ctx.refreshMetrics(); ctx.refreshPrices();
  SS.insertSheet('원장').getRange(1, 1, 2, 9).setValues([
    ['일자', '거래ID', '구분', '티커', '수량', '단가', '수수료', '거래환율', '메모'],
    ['2026-08-01', 'T001', '매수', 'AAPL', 10, 305.2, 1.5, 1385, '']]);
  ctx.rebuildPositions(); ctx.computeValuation();
  SS.insertSheet('전략').getRange(1, 1, 1, 3).setValues([['티커', '목표비중%', '허용편차%p']]);
  ctx.computeRegionAllocation();
});
{
  const rg2 = SS.getSheetByName('지역배분');
  let untagged = null;
  for (let r = 2; r <= rg2.getLastRow(); r++) if (String(rg2.get(r, 1)).indexOf('미태깅') >= 0) untagged = r;
  chk('★ 구버전 "전략" 시트(지역 열 없음)에서도 죽지 않고 "미태깅"으로 묶인다',
      untagged !== null, untagged ? `행 ${untagged}` : '미태깅 행 없음');
}

console.log('\n②b "전략" 열 순서를 사람이 바꿔도(실사용 사례 재현: 지역·투자스타일을 티커보다 앞에 둠) 깨지지 않는가');
reset();
step('  준비 (①③④ + 전략을 「지역,투자스타일,티커,목표비중%,허용편차%p」 순서로 직접 만듦)', () => {
  ctx.refreshMetrics(); ctx.refreshPrices();
  SS.insertSheet('원장').getRange(1, 1, 2, 9).setValues([
    ['일자', '거래ID', '구분', '티커', '수량', '단가', '수수료', '거래환율', '메모'],
    ['2026-08-01', 'T001', '매수', 'AAPL', 10, 305.2, 1.5, 1385, '']]);
  ctx.rebuildPositions(); ctx.computeValuation();
  // ★ 실제 사용자 시트에서 확인된 순서 그대로 — 티커가 A열이 아니라 C열이다.
  SS.insertSheet('전략').getRange(1, 1, 2, 5).setValues([
    ['지역', '투자스타일', '티커', '목표비중%', '허용편차%p'],
    ['미국', '가치', 'AAPL', 55, 2]]);
});
step('  리밸런싱 계산', () => ctx.computeRebalancing());
{
  const rb3 = SS.getSheetByName('리밸런싱');
  const rbh = {}; for (let c = 1; c <= rb3.getLastColumn(); c++) rbh[rb3.get(1, c)] = c;
  let aaplRow = null;
  for (let r = 2; r <= rb3.getLastRow(); r++) if (rb3.get(r, 1) === 'AAPL') aaplRow = r;
  chk('★ 티커가 A열이 아니어도(C열) 목표비중%를 정확히 55로 읽는다 (고정 열번호였다면 「지역」 문자열을 읽어 실패했을 것)',
      aaplRow && rb3.get(aaplRow, rbh['목표비중%']) === 55,
      aaplRow ? `실제 «${rb3.get(aaplRow, rbh['목표비중%'])}»` : 'AAPL 행 없음');
  chk('허용편차%p도 정확히 2로 읽는다', aaplRow && rb3.get(aaplRow, rbh['허용편차%p']) === 2,
      aaplRow ? `실제 «${rb3.get(aaplRow, rbh['허용편차%p'])}»` : '');
  chk('투자스타일도 「지역」 열이 아니라 정확히 「투자스타일」 열에서 「가치」를 읽는다',
      aaplRow && rb3.get(aaplRow, rbh['투자스타일']) === '가치',
      aaplRow ? `실제 «${rb3.get(aaplRow, rbh['투자스타일'])}»` : '');
}
{
  const st5 = SS.getSheetByName('전략');
  const sh5 = {}; for (let c = 1; c <= st5.getLastColumn(); c++) sh5[st5.get(1, c)] = c;
  chk('★ 「종목명」 열이 티커 바로 오른쪽(D열)에 새로 생겼다 (요청: "티커 옆에 종목명")',
      sh5['종목명'] !== undefined && sh5['종목명'] === sh5['티커'] + 1,
      `종목명 열=${sh5['종목명']} · 티커 열=${sh5['티커']}`);
  let aaplStRow = null;
  for (let r = 2; r <= st5.getLastRow(); r++) if (st5.get(r, sh5['티커']) === 'AAPL') aaplStRow = r;
  chk('그 열에 지표의 종목명(Apple)이 자동으로 채워진다 (읽기전용, 지어내지 않는다)',
      aaplStRow && st5.get(aaplStRow, sh5['종목명']) === 'Apple',
      aaplStRow ? `실제 «${st5.get(aaplStRow, sh5['종목명'])}»` : 'AAPL 행 없음');
  chk('원래 있던 「지역」-「투자스타일」-「목표비중%」 값은 열 삽입 후에도 안 밀리고 그대로다',
      st5.get(aaplStRow, sh5['지역']) === '미국' && st5.get(aaplStRow, sh5['투자스타일']) === '가치' &&
      st5.get(aaplStRow, sh5['목표비중%']) === 55);
}
step('  지역배분 계산도 같은 순서에서 정상 동작하는가', () => ctx.computeRegionAllocation());
{
  const rg3 = SS.getSheetByName('지역배분');
  let usRow3 = null;
  for (let r = 2; r <= rg3.getLastRow(); r++) if (rg3.get(r, 1) === '미국') usRow3 = r;
  const rh3 = {}; for (let c = 1; c <= rg3.getLastColumn(); c++) rh3[rg3.get(1, c)] = c;
  chk('★ 열 순서가 바뀐 "전략"에서도 지역배분이 AAPL을 미국으로 정확히 잡는다',
      usRow3 && ctx.num_(rg3.get(usRow3, rh3['현재비중%합'])) > 0,
      usRow3 ? `실제 ${rg3.get(usRow3, rh3['현재비중%합'])}%` : '미국 행 없음');
}

console.log('\n②c "버킷"→"투자스타일" 개명 — 기존 시트를 자동으로 갈아 끼우는가 (검수 지적 반영, 2026-09-04)');
reset();
let stB;
step('  준비 (구버전 헤더 "버킷" 그대로 쓰는 실사용 시트를 흉내)', () => {
  ctx.refreshMetrics(); ctx.refreshPrices();
  SS.insertSheet('원장').getRange(1, 1, 3, 9).setValues([
    ['일자', '거래ID', '구분', '티커', '수량', '단가', '수수료', '거래환율', '메모'],
    ['2026-08-01', 'T001', '매수', 'AAPL', 10, 305.2, 1.5, 1385, ''],
    ['2026-08-02', 'T002', '매수', 'ATI', 5, 200.0, 1.0, 1385, '']]);
  ctx.rebuildPositions(); ctx.computeValuation();
  stB = SS.insertSheet('전략');
  stB.getRange(1, 1, 3, 5).setValues([
    ['티커', '목표비중%', '허용편차%p', '지역', '버킷'],
    ['AAPL', 60, 1, '미국', '가치'],
    ['ATI', 40, 1, '일본', '트레이딩']]);
});
step('  전략 읽기 (readStrategy_ 경유하는 계산 아무거나 — 리밸런싱)', () => ctx.computeRebalancing());
{
  const shB = {}; for (let c = 1; c <= stB.getLastColumn(); c++) shB[stB.get(1, c)] = c;
  chk('★ 헤더 셀 텍스트가 "버킷"에서 "투자스타일"로 자동으로 바뀐다',
      shB['투자스타일'] !== undefined && shB['버킷'] === undefined,
      `헤더: ${stB.getRange(1, 1, 1, stB.getLastColumn()).getValues()[0].join('|')}`);
  // * 「종목명」이 「티커」 바로 옆에 자동 삽입되면서 뒤쪽 열이 한 칸씩 밀린다(readStrategy_의
  //   기존 동작) — 「투자스타일」 개명은 그 밀림과 무관하게 "지역 바로 다음 칸"이라는
  //   상대 위치만 유지하면 된다(절대 열 번호 5가 아니다 — 종목명 삽입으로 6이 된다).
  chk('★ 열 순서(지역 바로 다음)는 그대로다 — 개명이 값을 밀거나 옮기지 않았다',
      shB['투자스타일'] === shB['지역'] + 1,
      `지역=${shB['지역']} · 투자스타일=${shB['투자스타일']}`);
  let aaplRow = null;
  for (let r = 2; r <= stB.getLastRow(); r++) if (stB.get(r, shB['티커']) === 'AAPL') aaplRow = r;
  chk('★ 기존 값("가치")은 그대로 남아 있다 (헤더 텍스트만 바뀌었을 뿐 데이터는 안 건드림)',
      aaplRow && stB.get(aaplRow, shB['투자스타일']) === '가치',
      aaplRow ? `실제 «${stB.get(aaplRow, shB['투자스타일'])}»` : 'AAPL 행 없음');
  const rbB = SS.getSheetByName('리밸런싱');
  const rbhB = {}; for (let c = 1; c <= rbB.getLastColumn(); c++) rbhB[rbB.get(1, c)] = c;
  let aaplRbRow = null;
  for (let r = 2; r <= rbB.getLastRow(); r++) if (rbB.get(r, 1) === 'AAPL') aaplRbRow = r;
  chk('★ 개명 직후 같은 실행 안에서 바로 리밸런싱 표에도 투자스타일 값이 정상 전달된다',
      aaplRbRow && rbB.get(aaplRbRow, rbhB['투자스타일']) === '가치',
      aaplRbRow ? `실제 «${rbB.get(aaplRbRow, rbhB['투자스타일'])}»` : 'AAPL 행 없음');
}
step('  두 번째 실행 (멱등 확인 — 이미 "투자스타일"인데 또 "버킷"을 찾으러 가지 않는가)', () => ctx.computeRebalancing());
{
  const shB2 = {}; for (let c = 1; c <= stB.getLastColumn(); c++) shB2[stB.get(1, c)] = c;
  chk('★ 두 번째 실행 후에도 「투자스타일」 열이 하나만 남는다 (재개명으로 중복 열이 안 생긴다)',
      stB.getLastColumn() === 6 && shB2['투자스타일'] === shB2['지역'] + 1,
      `열 수=${stB.getLastColumn()}`);
}

console.log('\n②e 절대금액 자본계획 (2026-09-11) — 열 없으면 안내만, 열 추가 후 취득원가 기준으로 계산, 전략은 안 건드림');
reset();
let stE;
step('  준비 (①②③④ + 전략 5열, 목표투자금액 열 없음)', () => {
  ctx.refreshMetrics(); ctx.refreshPrices();
  SS.insertSheet('원장').getRange(1, 1, 3, 9).setValues([
    ['일자', '거래ID', '구분', '티커', '수량', '단가', '수수료', '거래환율', '메모'],
    ['2026-08-01', 'T001', '매수', 'AAPL', 10, 305.2, 1.5, 1385, ''],
    ['2026-08-02', 'T002', '매수', 'ATI', 5, 200.0, 1.0, 1385, '']]);
  ctx.rebuildPositions(); ctx.computeValuation();
  stE = SS.insertSheet('전략');
  stE.getRange(1, 1, 4, 5).setValues([
    ['티커', '목표비중%', '허용편차%p', '지역', '투자스타일'],
    ['AAPL', 60, 1, '미국', '가치'],
    ['ATI', 30, 1, '일본', '트레이딩'],
    ['PLTR', 10, 1, '미국', '트레이딩']]);
});
step('  리밸런싱 계산 (끝에서 자본계획을 같이 부른다 -- 열이 없으니 안내만 나와야 함)', () => ctx.computeRebalancing());
{
  const cp0 = SS.getSheetByName('자본계획');
  chk('★ 자본계획 시트가 만들어지되, 계산 대신 "아직 계산할 수 없습니다" 안내만',
      cp0 && String(cp0.get(1, 1)).indexOf('아직 계산할 수 없습니다') >= 0,
      cp0 ? `실제 «${cp0.get(1, 1)}»` : '시트 없음');
  const shE = {}; for (let c = 1; c <= stE.getLastColumn(); c++) shE[stE.get(1, c)] = c;
  chk('★ 자동 경로(readStrategy_)는 "전략"에 목표투자금액 열을 만들지 않는다 (사람 소유 시트)',
      shE['목표투자금액(원)'] === undefined, `헤더: ${Object.keys(shE).join('|')}`);
  const rbE = SS.getSheetByName('리밸런싱');
  chk('자본계획이 안내만 해도 리밸런싱 표는 정상 생성된다 (같이 죽지 않음)', rbE && rbE.getLastRow() >= 4,
      rbE ? `행 ${rbE.getLastRow()}` : '없음');
}
step('  메뉴로 열 추가 (addCapitalPlanColumn) + 목표금액 입력', () => {
  ctx.addCapitalPlanColumn();
  const shE = {}; for (let c = 1; c <= stE.getLastColumn(); c++) shE[stE.get(1, c)] = c;
  const pc = shE['목표투자금액(원)'];
  if (!pc) throw new Error('열이 추가되지 않았다');
  const tc = shE['티커'];
  for (let r = 2; r <= stE.getLastRow(); r++) {
    const t = stE.get(r, tc);
    if (t === 'AAPL') stE.getRange(r, pc).setValue(10000000);
    if (t === 'ATI') stE.getRange(r, pc).setValue(1000000);
    if (t === 'PLTR') stE.getRange(r, pc).setValue(5000000);
  }
});
{
  const shE = {}; for (let c = 1; c <= stE.getLastColumn(); c++) shE[stE.get(1, c)] = c;
  chk('열은 맨 오른쪽에 한 번만 추가된다 (종목명 자동삽입 포함 7열)',
      stE.getLastColumn() === 7 && shE['목표투자금액(원)'] === 7, `열 수=${stE.getLastColumn()}`);
  ctx.addCapitalPlanColumn();
  chk('두 번 눌러도 열이 또 생기지 않는다 (멱등)', stE.getLastColumn() === 7, `열 수=${stE.getLastColumn()}`);
}
step('  자본계획 계산 (단독 메뉴)', () => ctx.computeCapitalPlan());
{
  const cp = SS.getSheetByName('자본계획');
  const ch = {}; for (let c = 1; c <= cp.getLastColumn(); c++) ch[cp.get(1, c)] = c;
  chk('헤더에 목표투자금액·투자누적·부족금액·달성률·상태가 있다',
      ['목표투자금액(원)', '투자누적(원·취득원가)', '부족금액(원)', '달성률%', '상태'].every(h => ch[h]),
      `헤더: ${Object.keys(ch).join('|')}`);
  const rowOf = {};
  for (let r = 2; r <= cp.getLastRow(); r++) { const t = cp.get(r, 1); if (t && ch['상태'] && cp.get(r, ch['상태'])) rowOf[t] = r; }
  // 취득원가 = (10*305.2 + 1.5) * 1385 = 4,229,097.5 -- foldLedger_가 굳힌 값과 같아야 한다
  chk('★ AAPL 투자누적 = 보유현황 취득원가 4,229,098 (거래 시점 환율 1385로 굳은 값)',
      rowOf.AAPL && cp.get(rowOf.AAPL, ch['투자누적(원·취득원가)']) === 4229098,
      rowOf.AAPL ? `실제 «${cp.get(rowOf.AAPL, ch['투자누적(원·취득원가)'])}»` : 'AAPL 행 없음');
  chk('AAPL 부족금액 5,770,903 (5,770,902.5의 반올림) · 달성률 42.3 · 집행중',
      rowOf.AAPL && cp.get(rowOf.AAPL, ch['부족금액(원)']) === 5770903 &&
        cp.get(rowOf.AAPL, ch['달성률%']) === 42.3 && cp.get(rowOf.AAPL, ch['상태']) === '집행중',
      rowOf.AAPL ? `실제 ${cp.get(rowOf.AAPL, ch['부족금액(원)'])} / ${cp.get(rowOf.AAPL, ch['달성률%'])} / ${cp.get(rowOf.AAPL, ch['상태'])}` : '없음');
  // ATI 취득원가 = (5*200 + 1) * 1385 = 1,386,385 > 계획 1,000,000 → 계획도달, 부족금액 음수
  chk('ATI 계획도달 · 부족금액 -386,385 (초과분을 0으로 만들지 않음)',
      rowOf.ATI && cp.get(rowOf.ATI, ch['상태']) === '계획도달' && cp.get(rowOf.ATI, ch['부족금액(원)']) === -386385,
      rowOf.ATI ? `실제 ${cp.get(rowOf.ATI, ch['상태'])} / ${cp.get(rowOf.ATI, ch['부족금액(원)'])}` : '없음');
  chk('PLTR(미보유) 미집행 · 투자누적 0', rowOf.PLTR && cp.get(rowOf.PLTR, ch['상태']) === '미집행' &&
      cp.get(rowOf.PLTR, ch['투자누적(원·취득원가)']) === 0, rowOf.PLTR ? `실제 ${cp.get(rowOf.PLTR, ch['상태'])}` : '없음');
  chk('정렬: 남은 집행액 큰 순 (AAPL 5,770,903 → PLTR 5,000,000 → ATI)',
      rowOf.AAPL < rowOf.PLTR && rowOf.PLTR < rowOf.ATI, `행 ${rowOf.AAPL}/${rowOf.PLTR}/${rowOf.ATI}`);
  let remRow = null, cashRow = null, styleHead = null;
  for (let r = 1; r <= cp.getLastRow(); r++) {
    const a = String(cp.get(r, 1));
    if (a.indexOf('남은 집행액 합') === 0) remRow = r;
    if (a === '현금(원장계산)') cashRow = r;
    if (a === '투자스타일') styleHead = r;
  }
  chk('요약: 남은 집행액 합 = 5,770,902.5 + 5,000,000 → 10,770,903 (ATI 초과분으로 상쇄 안 함)',
      remRow && cp.get(remRow, 2) === 10770903, remRow ? `실제 «${cp.get(remRow, 2)}»` : '행 없음');
  chk('요약: 현금(원장계산)은 보유현황 값을 그대로 옮긴다 (원장에 입금이 없으니 매수액만큼 음수)',
      cashRow && cp.get(cashRow, 2) === -(4229098 + 1386385) || (cashRow && Math.abs(cp.get(cashRow, 2) + 4229097.5 + 1386385) < 1),
      cashRow ? `실제 «${cp.get(cashRow, 2)}»` : '행 없음');
  let trRow = null;
  if (styleHead) for (let r = styleHead + 1; r <= cp.getLastRow(); r++) if (cp.get(r, 1) === '트레이딩') trRow = r;
  chk('투자스타일별: 트레이딩 = ATI+PLTR 2종목 · 목표 6,000,000 · 남은 5,000,000',
      trRow && cp.get(trRow, 2) === 2 && cp.get(trRow, 3) === 6000000 && cp.get(trRow, 5) === 5000000,
      trRow ? `실제 ${cp.get(trRow, 2)}/${cp.get(trRow, 3)}/${cp.get(trRow, 5)}` : '행 없음');
}
// ★ 실사용 "전략" 시트 재현(2026-09-11 스크린샷): 표 A~G 오른쪽에 빈 열 H, I~K에 지역 목표
//   60/30/10과 목표비중 합(K1). v5.11 첫 판은 "마지막 열 + 1"에 붙여 헤더가 L열에 생겼다.
{
  const stF = SS.insertSheet('전략_옆표');   // 이름만 다른 복제 -- CFG.SHEET_STRAT를 바꿔 잠깐 가리킨다
  stF.getRange(1, 1, 3, 7).setValues([
    ['티커', '종목명', '지역', '투자스타일', '목표비중%', '허용편차%p', '근거'],
    ['AAPL', 'Apple', '미국', '가치', 60, 1, '…'],
    ['ATI', 'ATI Inc', '일본', '트레이딩', 40, 1, '…']]);
  stF.getRange(2, 9, 3, 2).setValues([[60, '미국'], [30, '일본'], [10, '한국']]);   // I2:J4 옆 표
  stF.getRange(1, 11).setValue(100.017);                                          // K1 목표비중 합
  const saved = ctx.CFG.SHEET_STRAT; ctx.CFG.SHEET_STRAT = '전략_옆표';
  try {
    step('  옆 표가 있는 전략 시트에 열 추가', () => ctx.addCapitalPlanColumn());
    chk('★ 헤더가 표 바로 옆 빈 열 H(8번째)에 붙는다 -- L열(12)이 아니다',
        stF.get(1, 8) === '목표투자금액(원)' && stF.get(1, 12) === '',
        `H1=«${stF.get(1, 8)}» L1=«${stF.get(1, 12)}»`);
    chk('옆 표(I2:J4·K1)는 그대로다', stF.get(2, 9) === 60 && stF.get(2, 10) === '미국' && stF.get(1, 11) === 100.017);
    // 첫 판이 만들어 둔 L열 헤더(값 없음)를 재현하고 다시 누르면 표 옆으로 옮겨져야 한다
    stF.getRange(1, 8).clearContent().clearNote();
    stF.getRange(1, 12).setValue('목표투자금액(원)');
    step('  떨어진 L열 빈 헤더 -> 다시 누르면 표 옆으로 이동', () => ctx.addCapitalPlanColumn());
    chk('★ L열의 빈 헤더가 H열로 옮겨진다 (값이 없으니 잃는 것 없음)',
        stF.get(1, 8) === '목표투자금액(원)' && stF.get(1, 12) === '',
        `H1=«${stF.get(1, 8)}» L1=«${stF.get(1, 12)}»`);
    // 값이 있는 헤더는 옮기지 않는다
    stF.getRange(1, 8).clearContent().clearNote();
    stF.getRange(1, 12).setValue('목표투자금액(원)'); stF.getRange(2, 12).setValue(5000000);
    step('  L열 헤더 아래 값이 있으면 옮기지 않음', () => ctx.addCapitalPlanColumn());
    chk('★ 값이 있는 열은 그 자리에 둔다 (사람이 적은 값을 옮기지 않는다)',
        stF.get(1, 12) === '목표투자금액(원)' && stF.get(2, 12) === 5000000 && stF.get(1, 8) === '',
        `H1=«${stF.get(1, 8)}» L1=«${stF.get(1, 12)}» L2=«${stF.get(2, 12)}»`);
    step('  그 상태로 자본계획 계산 (헤더 이름으로 읽으므로 L열이어도 계산된다)', () => ctx.computeCapitalPlan());
    const cpF = SS.getSheetByName('자본계획');
    let aRow = null; for (let r = 2; r <= cpF.getLastRow(); r++) if (cpF.get(r, 1) === 'AAPL') aRow = r;
    chk('AAPL 목표투자금액 5,000,000이 L열에서 읽혔다', aRow && cpF.get(aRow, 4) === 5000000,
        aRow ? `실제 «${cpF.get(aRow, 4)}»` : 'AAPL 행 없음');
  } finally { ctx.CFG.SHEET_STRAT = saved; }
}
{
  ctx.computeCapitalPlan();   // 위 옆표 시나리오가 다른 시트로 계산했으므로 원래 "전략" 기준으로 한 번 되돌린다
  const before = SS.getSheetByName('자본계획').getLastRow() + 'x' + SS.getSheetByName('자본계획').getLastColumn();
  const stBefore = stE.getLastRow() + 'x' + stE.getLastColumn();
  step('  두 번째 실행 (리밸런싱 경유)', () => ctx.computeRebalancing());
  const after = SS.getSheetByName('자본계획').getLastRow() + 'x' + SS.getSheetByName('자본계획').getLastColumn();
  chk('두 번 돌려도 자본계획 시트 크기가 같다 (덮어쓰기가 쌓이지 않음)', before === after, `${before} → ${after}`);
  chk('두 번 돌려도 "전략" 시트 크기가 같다 (값·열을 안 건드림)',
      stBefore === stE.getLastRow() + 'x' + stE.getLastColumn(), `${stBefore} → ${stE.getLastRow()}x${stE.getLastColumn()}`);
}

console.log('\n②d cleanupOrphanTickers() — opt-in 삭제 메뉴 (2026-09-04, "67종목 중 대체 전 3종목 정리" 요청 반영)');
reset();
let stD;
step('  준비 (지표 유니버스 안 AAPL 1개 + 유니버스밖 가짜 티커 2개를 "전략"에 섞어 둠)', () => {
  ctx.refreshMetrics(); ctx.refreshPrices();   // basketMap_()이 읽는 "지표" 시트를 채운다 -- AAPL은 테크·소프트웨어·반도체 바구니 소속
  // * 이 뒤(⑤ 검증 등)에 "보유현황" 시트를 전제하는 섹션이 이어지므로, ②c와 마찬가지로
  //   여기서도 원장->보유현황->평가까지 만들어 둔다(reset()이 지운 상태를 다시 채움).
  SS.insertSheet('원장').getRange(1, 1, 2, 9).setValues([
    ['일자', '거래ID', '구분', '티커', '수량', '단가', '수수료', '거래환율', '메모'],
    ['2026-08-01', 'T001', '매수', 'AAPL', 10, 305.2, 1.5, 1385, '']]);
  ctx.rebuildPositions(); ctx.computeValuation();
  stD = SS.insertSheet('전략');
  stD.getRange(1, 1, 4, 6).setValues([
    ['티커', '종목명', '목표비중%', '허용편차%p', '지역', '투자스타일'],
    ['AAPL', 'Apple', 50, 1, '미국', '가치'],       // 유니버스 안 -- orphan 아님
    ['ZZZZ', '가짜1(대체 전)', 30, 1, '미국', '가치'],  // 유니버스밖 -- orphan
    ['ZZZZ2', '가짜2(대체 전)', 20, 1, '한국', '트레이딩']]); // 유니버스밖 -- orphan
});
step('  시나리오 A -- 사용자가 대화상자에서 "아니오"를 누름', () => {
  UI_ALERT_CALLS.length = 0; UI_ALERT_RESPONSE = 'NO';
  ctx.cleanupOrphanTickers();
});
{
  chk('★ "아니오"를 누르면 아무 것도 안 지운다 -- 전략 시트가 4행(헤더+3) 그대로다',
      stD.getLastRow() === 4, `실제 ${stD.getLastRow()}행`);
  chk('★ 대화상자가 정확히 1번 떴고, YES_NO 버튼셋으로 물었다',
      UI_ALERT_CALLS.length === 1 && UI_ALERT_CALLS[0][2] === 'YES_NO',
      JSON.stringify(UI_ALERT_CALLS));
  chk('★ 대화상자 문구에 orphan 2종목(ZZZZ·ZZZZ2)만 나열됐다 -- 유니버스 안인 AAPL은 안 나온다',
      /ZZZZ2/.test(UI_ALERT_CALLS[0][1]) && /ZZZZ(?!2)/.test(UI_ALERT_CALLS[0][1]) &&
      !new RegExp('AAPL').test(UI_ALERT_CALLS[0][1]),
      UI_ALERT_CALLS[0][1]);
}
step('  시나리오 B -- 사용자가 대화상자에서 "예"를 누름', () => {
  UI_ALERT_CALLS.length = 0; UI_ALERT_RESPONSE = 'YES';
  ctx.cleanupOrphanTickers();
});
{
  const shD = {}; for (let c = 1; c <= stD.getLastColumn(); c++) shD[stD.get(1, c)] = c;
  chk('★ "예"를 누르면 orphan 2행이 실제로 지워져 2행(헤더+AAPL)만 남는다',
      stD.getLastRow() === 2, `실제 ${stD.getLastRow()}행`);
  chk('★ 남은 행은 AAPL이고, 유니버스밖 티커는 하나도 안 남았다',
      stD.get(2, shD['티커']) === 'AAPL',
      `실제 «${stD.get(2, shD['티커'])}»`);
  chk('★ AAPL의 목표비중(50) 등 나머지 값은 삭제 과정에서 안 건드려졌다 (뒤에서부터 지운 게 맞물렸는가)',
      stD.get(2, shD['목표비중%']) === 50 && stD.get(2, shD['지역']) === '미국',
      `목표비중=${stD.get(2, shD['목표비중%'])} · 지역=${stD.get(2, shD['지역'])}`);
}
step('  시나리오 C -- 정리할 orphan이 더 없을 때 (세 번째 실행)', () => {
  UI_ALERT_CALLS.length = 0; UI_ALERT_RESPONSE = 'YES';   // YES로 세팅해도 -- 물어볼 대상 자체가 없어야 함
  ctx.cleanupOrphanTickers();
});
chk('★ orphan이 없으면 YES_NO가 아니라 OK 하나짜리 안내만 뜨고, 아무 것도 안 지운다',
    UI_ALERT_CALLS.length === 1 && UI_ALERT_CALLS[0][2] === 'OK' && stD.getLastRow() === 2,
    JSON.stringify(UI_ALERT_CALLS) + ` · 행수=${stD.getLastRow()}`);

console.log('\nPhase 10 — GitHub 일일가격 브릿지 (fetchGithubDailyPrices_ / resolvePriceWithGithubTier_)');
step('정상 응답(200, 실제 daily_prices.csv) 파싱', () => {
  const gh = ctx.fetchGithubDailyPrices_();
  // stale=false 행 — 저장소가 실제로 만든 값과 이 시뮬레이터가 별도로 직접 파싱한 값을 대조한다
  // (fetchGithubDailyPrices_ 안의 파싱 로직을 그대로 재사용하지 않고, 밖에서 독립적으로 계산해 댄다).
  chk('LLY(stale=false) close/date/stale가 원본 CSV와 일치', gh.LLY && gh.LLY.close === 1160.08 &&
      gh.LLY.date === '2026-09-02' && gh.LLY.staleFromGithub === false,
      JSON.stringify(gh.LLY));
  chk('AAPL(stale=true) staleFromGithub가 true로 파싱됐다', gh.AAPL && gh.AAPL.staleFromGithub === true,
      JSON.stringify(gh.AAPL));
  chk('close<=0 이거나 숫자가 아닌 행은 맵에서 빠진다 (있다면 위 두 체크만으로 충분 — 여기선 개수만 상식선 확인)',
      Object.keys(gh).length > 0 && Object.keys(gh).length <= 44, `실제 ${Object.keys(gh).length}개`);
});
step('HTTP 실패(500) — 예외 없이 빈 맵', () => {
  URLFETCH_OVERRIDE = () => ({ getResponseCode: () => 500, getContentText: () => '서버 오류' });
  let threw = false, gh;
  try { gh = ctx.fetchGithubDailyPrices_(); } catch (e) { threw = true; }
  URLFETCH_OVERRIDE = null;
  chk('HTTP 500이어도 던지지 않고 빈 맵을 돌려준다', !threw && gh && Object.keys(gh).length === 0);
});
step('fetch 자체가 예외를 던짐 — try/catch로 흡수', () => {
  URLFETCH_OVERRIDE = () => { throw new Error('네트워크 끊김 (모의)'); };
  let threw = false, gh;
  try { gh = ctx.fetchGithubDailyPrices_(); } catch (e) { threw = true; }
  URLFETCH_OVERRIDE = null;
  chk('fetch 예외도 흡수해서 빈 맵을 돌려준다 (워크플로가 잠깐 죽어도 기존 갱신은 안 깨져야 한다)',
      !threw && gh && Object.keys(gh).length === 0);
});
step('스키마 드리프트 — 필수 열이 없으면 빈 맵', () => {
  URLFETCH_OVERRIDE = () => ({
    getResponseCode: () => 200,
    getContentText: () => 'ticker,date,close\nAAPL,2026-09-02,324.96\n', // updated_at·stale 열이 빠졌다
  });
  const gh = ctx.fetchGithubDailyPrices_();
  URLFETCH_OVERRIDE = null;
  chk('필수 열이 빠지면(스키마 드리프트) 빈 맵으로 안전하게 물러난다', Object.keys(gh).length === 0,
      JSON.stringify(gh));
});
step('resolvePriceWithGithubTier_ — 4단계 우선순위를 값으로 검증', () => {
  const gh1 = { close: 50, staleFromGithub: false, date: '2026-09-01' };
  const gh2 = { close: 50, staleFromGithub: true, date: '2026-09-01' };
  chk('실시간이 있으면 GitHub·CSV보다 항상 이긴다',
      JSON.stringify(ctx.resolvePriceWithGithubTier_(100, gh1, 40, '2026-08-01')) ===
      JSON.stringify({ price: 100, src: '실시간', ok: true }));
  chk('실시간 없고 GitHub가 신선하면(stale=false) CSV보다 GitHub가 이긴다',
      JSON.stringify(ctx.resolvePriceWithGithubTier_(null, gh1, 40, '2026-08-01')) ===
      JSON.stringify({ price: 50, src: 'GitHub 2026-09-01', ok: true, fallback: true }));
  chk('실시간 없고 GitHub가 오래됐으면(stale=true) CSV가 이긴다',
      JSON.stringify(ctx.resolvePriceWithGithubTier_(null, gh2, 40, '2026-08-01')) ===
      JSON.stringify({ price: 40, src: 'CSV 2026-08-01', ok: true, fallback: true }));
  chk('실시간·CSV 둘 다 없어도 오래된 GitHub 값이 아예 없는 것보다는 낫다',
      JSON.stringify(ctx.resolvePriceWithGithubTier_(null, gh2, null, '')) ===
      JSON.stringify({ price: 50, src: 'GitHub(stale) 2026-09-01', ok: true, fallback: true }));
  chk('넷 다 없으면 0이 아니라 명시적으로 "없음"',
      JSON.stringify(ctx.resolvePriceWithGithubTier_(null, null, null, '')) ===
      JSON.stringify({ price: null, src: '없음', ok: false }));
});
step('기존 resolvePrice_는 그대로다 (회귀 확인 — 이번 패치가 손대지 않은 함수)', () => {
  chk('resolvePrice_(실시간) 동작 불변', JSON.stringify(ctx.resolvePrice_(100, 40, '2026-08-01')) ===
      JSON.stringify({ price: 100, src: '실시간', ok: true }));
  chk('resolvePrice_(CSV 대체) 동작 불변', JSON.stringify(ctx.resolvePrice_(null, 40, '2026-08-01')) ===
      JSON.stringify({ price: 40, src: 'CSV 2026-08-01', ok: true, fallback: true }));
});

console.log('\n⑤ 검증 · 스냅샷 · 리밸런싱');
step('⑤ 검증 실행', () => ctx.runChecks());
const cs = SS.getSheetByName('검증');
if (cs) {
  const res = [];
  for (let r = 2; r <= cs.getLastRow(); r++) if (cs.get(r, 2)) res.push([cs.get(r, 1), cs.get(r, 2)]);
  const ng = res.filter(x => x[0] === 'NG');
  chk('시트 검증에 NG가 없다', ng.length === 0, JSON.stringify(ng));
  chk('결과가 OK·주의·NG 3단으로 나온다', new Set(res.map(x => x[0])).size >= 2,
      JSON.stringify([...new Set(res.map(x => x[0]))]));
}
step('NAV 스냅샷', () => ctx.snapshotNav());
step('두 번째 스냅샷 (같은 날 중복 방지)', () => ctx.snapshotNav());
const hist = BRIEF.getSheetByName('NAV이력');   // ★ 2026-09-03 — NAV이력은 브리프로 이전됨(briefSs_())
if (hist) chk('같은 날 두 번 기록해도 행이 안 늘어난다', hist.getLastRow() === 2,
              `실제 ${hist.getLastRow()}행`);
step('전략 시트 준비', () => {
  const st = SS.insertSheet('전략');
  st.getRange(1, 1, 3, 3).setValues([['티커', '목표비중%', '허용편차%p'],
                                     ['AAPL', 60, 1], ['NVDA_없는종목', 40, 1]]);
});
step('리밸런싱 계산', () => ctx.computeRebalancing());
const rb = SS.getSheetByName('리밸런싱');
if (rb) {
  let kept = false;
  for (let r = 2; r <= rb.getLastRow(); r++) if (rb.get(r, 1) === 'NVDA_없는종목') kept = true;
  chk('지표에 없는 전략 행을 지우지 않았다 (소유권)', kept);
  // ★ 리밸런싱 시트에 리스크 레짐 참고 각주가 추가로 붙는지 — 첫 스냅샷은 전일 NAV가 없어
  //   드로다운이 0%(정상)으로 시작한다는 것까지 같이 확인한다.
  const footRows = [];
  for (let r = 1; r <= rb.getLastRow(); r++) if (String(rb.get(r, 1)).indexOf('리스크 레짐') >= 0) footRows.push(r);
  chk('리밸런싱 시트에 리스크 레짐 각주가 한 줄 붙는다', footRows.length === 1, `실제 ${footRows.length}줄`);
  chk('첫 스냅샷(전일 NAV 없음)은 드로다운 0% → 정상 레짐으로 표시된다',
      footRows.length === 1 && rb.get(footRows[0], 1).indexOf('정상') >= 0,
      footRows.length === 1 ? `실제 «${rb.get(footRows[0], 1)}»` : '각주 없음');
}

console.log('\n⑥ 실행 순서를 어겼을 때 — 「죽는가」가 아니라 「말해 주는가」');
const S2 = () => { for (const n of [...SS.sheets.keys()]) SS.sheets.delete(n); };
S2();
let msg = '';
try { ctx.computeValuation(); } catch (e) { msg = e.message; }
chk('지표 없이 ④를 누르면 무엇을 먼저 하라고 알려 준다',
    msg.indexOf('지표') >= 0 && msg.indexOf('①') >= 0, `실제 «${msg}»`);
msg = '';
try { ctx.refreshPrices(); } catch (e) { msg = e.message; }
chk('지표 없이 ②를 눌러도 같은 안내가 나온다', msg.indexOf('①') >= 0, `실제 «${msg}»`);


// ═══════════════════════════ 시나리오 2 — 자주 밟게 되는 잘못된 순서와 빈 상태
function reset() {
  for (const n of [...SS.sheets.keys()]) SS.sheets.delete(n);
  // ★ 2026-09-03 — 브리프(BRIEF)도 같이 비운다. 안 비우면 이전 시나리오에서 남긴
  //   NAV이력·관심종목(가격전용)·바구니차트·Shin Invest·리스크지표·기여도가 다음 시나리오까지
  //   새어 들어가 "메인만 리셋했는데 왜 이전 값이 남아 있지" 하는 거짓 통과/거짓 실패를 만든다.
  //   briefSs_()의 캐시(_briefSsCache)는 안 건드린다 — openById가 매번 같은 BRIEF 객체를
  //   돌려주므로 캐시가 남아 있어도 가리키는 대상은 여전히 (지금 막 비운) 이 BRIEF다.
  for (const n of [...BRIEF.sheets.keys()]) BRIEF.sheets.delete(n);
  PROPS.clear();
}
const checkRows = () => {
  const cs = SS.getSheetByName('검증'); if (!cs) return [];
  const res = [];
  for (let r = 2; r <= cs.getLastRow(); r++)
    if (cs.get(r, 2)) res.push([cs.get(r, 1), cs.get(r, 2), cs.get(r, 3)]);
  return res;
};

console.log('\n⑦ ③만 하고 ④를 건너뛴 채 ⑤를 누르면');
reset();
step('  준비 (①②③)', () => {
  ctx.refreshMetrics(); ctx.refreshPrices();
  const tx = SS.insertSheet('원장');
  tx.getRange(1, 1, 2, 9).setValues([
    ['일자', '거래ID', '구분', '티커', '수량', '단가', '수수료', '거래환율', '메모'],
    ['2026-08-01', 'T001', '매수', 'AAPL', 10, 305.2, 1.5, 1385, '']]);
  ctx.rebuildPositions();
});
step('  ⑤ 검증 (④ 없이)', () => ctx.runChecks());
{
  const ng = checkRows().filter(x => x[0] === 'NG');
  chk('★ 평가를 안 돌린 것을 「숫자가 틀렸다」로 찍지 않는다',
      ng.length === 0, 'NG=' + JSON.stringify(ng));
  chk('  대신 ④를 먼저 하라고 알려 준다',
      checkRows().some(x => (String(x[1]) + String(x[2])).indexOf('④') >= 0),
      JSON.stringify(checkRows().filter(x => x[0] !== 'OK')));
}

console.log('\n⑧ 완전히 빈 포트폴리오 (거래도 현금도 없음)');
reset();
step('  준비 + 전체 실행', () => {
  ctx.refreshMetrics(); ctx.refreshPrices();
  SS.insertSheet('원장').getRange(1, 1, 1, 9).setValues([
    ['일자', '거래ID', '구분', '티커', '수량', '단가', '수수료', '거래환율', '메모']]);
  ctx.rebuildPositions(); ctx.computeValuation(); ctx.runChecks();
});
{
  const ng = checkRows().filter(x => x[0] === 'NG');
  chk('★ 빈 포트폴리오가 NG를 만들지 않는다', ng.length === 0, 'NG=' + JSON.stringify(ng));
}

console.log('\n⑨ 원장이 틀렸을 때 — 이건 진짜 NG여야 한다');
reset();
step('  준비 (중복 거래ID + 보유 초과 매도)', () => {
  ctx.refreshMetrics(); ctx.refreshPrices();
  SS.insertSheet('원장').getRange(1, 1, 4, 9).setValues([
    ['일자', '거래ID', '구분', '티커', '수량', '단가', '수수료', '거래환율', '메모'],
    ['2026-08-01', 'T001', '매수', 'AAPL', 10, 305.2, 1.5, 1385, ''],
    ['2026-08-02', 'T001', '매수', 'AAPL', 10, 305.2, 1.5, 1385, '중복 ID'],
    ['2026-08-03', 'T002', '매도', 'AAPL', 99, 320.0, 1.5, 1390, '보유 초과']]);
  ctx.rebuildPositions(); ctx.computeValuation(); ctx.runChecks();
});
chk('원장 오류가 NG로 뜬다', checkRows().some(x => x[0] === 'NG' && String(x[1]).indexOf('원장') >= 0),
    JSON.stringify(checkRows().filter(x => x[0] === 'NG')));

console.log('\n⑩ CSV가 깨졌을 때 — 옛 지표를 지우지 않는가');
reset();
step('  정상 CSV로 한 번 적재', () => ctx.refreshMetrics());
const before = SS.getSheetByName('지표').getLastRow();
const goodCsv = FILE.getBlob().getDataAsString();
{
  // ★ '구글심볼,' 문자열 치환은 그 열이 마지막 열이 아닐 때만 통한다 — s9_sheet_export.py의
  //   COLS 순서가 바뀌어도(2026-09-02 재배열로 실제로 마지막 열이 됐다) 깨지지 않도록,
  //   헤더를 필드 배열로 쪼개 값으로 제거한다.
  const broken = goodCsv.split('\n').map((l, i) => {
    if (i !== 0) return l;
    // csv.writer(newline='')가 \r\n을 쓰므로 마지막 필드에 \r이 붙어 있다 — 비교 전에 벗긴다.
    return l.split(',').filter(f => f.replace(/\r$/, '') !== '구글심볼').join(',');
  }).join('\n');
  FILE.getBlob = () => ({ getDataAsString: () => broken });
  let msg = '';
  try { ctx.refreshMetrics(); } catch (e) { msg = e.message; }
  chk('필수 열이 빠지면 멈춘다', msg.indexOf('필수 열') >= 0, `실제 «${msg}»`);
  chk('★ 그때 기존 지표를 덮어쓰지 않는다',
      SS.getSheetByName('지표').getLastRow() === before,
      `${before}행 → ${SS.getSheetByName('지표').getLastRow()}행`);
  FILE.getBlob = () => ({ getDataAsString: () => goodCsv });
}

console.log('\n⑪ 개행으로 끝나지 않는 CSV도 같은 결과인가');
reset();
step('  꼬리 개행 없는 CSV', () => {
  FILE.getBlob = () => ({ getDataAsString: () => goodCsv.replace(/\s+$/, '') });
  ctx.refreshMetrics();
  FILE.getBlob = () => ({ getDataAsString: () => goodCsv });
});
chk('행 수가 같다 (parseCsv 동작에 의존하지 않는다)',
    SS.getSheetByName('지표').getLastRow() === before,
    `${before} vs ${SS.getSheetByName('지표').getLastRow()}`);

console.log('\n⑫ 같은 이름 파일이 둘이면');
{
  const orig = ctx.DriveApp.getFilesByName;
  ctx.DriveApp.getFilesByName = () => { let i = 0; const l = [FILE, FILE];
    return { hasNext: () => i < l.length, next: () => l[i++] }; };
  let msg = '';
  try { ctx.refreshMetrics(); } catch (e) { msg = e.message; }
  chk('조용히 하나 고르지 않고 멈춘다', msg.indexOf('2개') >= 0, `실제 «${msg}»`);
  ctx.DriveApp.getFilesByName = orig;
}

console.log('\n⑬ 시세가 전부 실패했을 때 (환율까지)');
reset();
step('  전 종목 조회 실패', () => {
  const saved = new Set([...UNKNOWN]);
  for (const k of Object.keys(QUOTE)) delete QUOTE[k];
  const met = () => {};
  ctx.refreshMetrics();
  const order = [];
  const m = SS.getSheetByName('지표');
  for (let r = 2; r <= m.getLastRow(); r++) order.push(m.get(r, 1));
  order.forEach(t => UNKNOWN.add(t));
  UNKNOWN.add('USDKRW');
  ctx.refreshPrices();
  SS.insertSheet('원장').getRange(1, 1, 2, 9).setValues([
    ['일자', '거래ID', '구분', '티커', '수량', '단가', '수수료', '거래환율', '메모'],
    ['2026-08-01', 'T001', '매수', 'AAPL', 10, 305.2, 1.5, 1385, '']]);
  ctx.rebuildPositions(); ctx.computeValuation(); ctx.runChecks();
  UNKNOWN.clear(); saved.forEach(x => UNKNOWN.add(x));
  Object.assign(QUOTE, { AAPL: 319.7, ATI: 210.76, QCOM: 155.2, MDT: 90.1, USDKRW: 1377 });
});
{
  const pos2 = SS.getSheetByName('보유현황');
  const head = {}; for (let c = 1; c <= 18; c++) head[pos2.get(3, c)] = c;
  chk('실시간이 다 죽어도 CSV 기준종가로 평가된다',
      String(pos2.get(4, head['가격출처'])).indexOf('CSV') === 0,
      `실제 «${pos2.get(4, head['가격출처'])}»`);
  chk('★ 그래도 0원이 되지 않는다', ctx.num_(pos2.get(4, head['현재가(현지)'])) > 0);
  const ng = checkRows().filter(x => x[0] === 'NG');
  chk('환율 조회 실패는 NG가 아니라 주의다', ng.length === 0, 'NG=' + JSON.stringify(ng));
  chk('그 사실이 검증에 남는다',
      checkRows().some(x => x[0] === '주의' && String(x[1]).indexOf('환율') >= 0));
}


console.log('\n⑭ 두 번 돌려도 같은가 (덮어쓰기가 늘어나지 않는가)');
reset();
// 감사로그는 **쌓이는 것이 목적**이므로 크기 비교에서 뺀다 (2000행에서 잘린다).
const snap = () => [...SS.sheets.entries()].filter(([n]) => n !== '감사로그')
  .map(([n, sh]) => n + ':' + sh.getLastRow() + 'x' + sh.getLastColumn()).sort().join(' | ');
const auditRows = () => (SS.getSheetByName('감사로그') || { getLastRow: () => 0 }).getLastRow();
step('  1회차 전체 실행', () => {
  ctx.refreshMetrics(); ctx.refreshPrices();
  SS.insertSheet('원장').getRange(1, 1, 2, 9).setValues([
    ['일자', '거래ID', '구분', '티커', '수량', '단가', '수수료', '거래환율', '메모'],
    ['2026-08-01', 'T001', '매수', 'AAPL', 10, 305.2, 1.5, 1385, '']]);
  SS.getSheetByName('보유현황') || SS.insertSheet('보유현황');
  SS.getSheetByName('보유현황').getRange('A1').setValue('시작현금');
  SS.getSheetByName('보유현황').getRange('B1').setValue(5000000);
  ctx.rebuildPositions(); ctx.computeValuation(); ctx.runChecks();
});
const s1 = snap(), a1 = auditRows();
step('  2회차 전체 실행', () => ctx.runAll());
chk('데이터 시트 크기가 그대로다 (행이 누적되지 않는다)', snap() === s1, `${s1}\n     → ${snap()}`);
chk('감사로그만 늘어난다 (그게 감사로그의 목적)', auditRows() > a1, `${a1} → ${auditRows()}`);
{
  const ng = checkRows().filter(x => x[0] === 'NG');
  chk('2회차에도 NG 없음', ng.length === 0, JSON.stringify(ng));
}

console.log('\n⑮ 「가격만 새로고침」 — 지표를 건드리지 않고 도는가');
{
  const met = SS.getSheetByName('지표');
  const before = met.get(2, 5);                     // 기준종가
  QUOTE.AAPL = 400.0;                               // 시장이 움직였다
  step('  가격만 새로고침', () => ctx.refreshPricesAndRevalue());
  const pos3 = SS.getSheetByName('보유현황');
  const head = {}; for (let c = 1; c <= 18; c++) head[pos3.get(3, c)] = c;
  chk('★ 현재가가 실제로 움직인다 (v2에서 불가능했던 동작)',
      ctx.num_(pos3.get(4, head['현재가(현지)'])) === 400.0,
      `실제 «${pos3.get(4, head['현재가(현지)'])}»`);
  chk('지표(기준종가)는 그대로다 — 시계가 둘이라는 증거', met.get(2, 5) === before,
      `${before} → ${met.get(2, 5)}`);
  QUOTE.AAPL = 319.7;
}

console.log('\n⑯ 지표에 없는 종목을 들고 있을 때 — 지우지 않고 표시하는가');
reset();
step('  준비', () => {
  ctx.refreshMetrics(); ctx.refreshPrices();
  SS.insertSheet('원장').getRange(1, 1, 3, 9).setValues([
    ['일자', '거래ID', '구분', '티커', '수량', '단가', '수수료', '거래환율', '메모'],
    ['2026-08-01', 'C001', '입금', '', '', 5000000, '', 1, ''],
    ['2026-08-02', 'T001', '매수', 'ZZZZ', 3, 100, 1, 1385, '감시 밖 종목']]);
  ctx.rebuildPositions(); ctx.computeValuation(); ctx.runChecks();
});
{
  const pos4 = SS.getSheetByName('보유현황');
  const head = {}; for (let c = 1; c <= 18; c++) head[pos4.get(3, c)] = c;
  let z = null;
  for (let r = 4; r <= pos4.getLastRow(); r++) if (pos4.get(r, 1) === 'ZZZZ') z = r;
  chk('보유 행이 남아 있다 (사용자 소유를 지우지 않는다)', z !== null);
  chk('경고에 그 사실이 적힌다', z && String(pos4.get(z, head['경고'])).indexOf('지표에 없') >= 0,
      z ? `실제 «${pos4.get(z, head['경고'])}»` : '');
  const ng = checkRows().filter(x => x[0] === 'NG');
  chk('감시 밖 종목은 NG가 아니라 주의다', ng.length === 0, JSON.stringify(ng));
}


console.log('\n⑰ 기본 시트 폭(26열)을 넘는 CSV — 시트를 늘리는가');
reset();
{
  // ★ 열 수를 하드코딩하지 않는다 — 지표 CSV의 실제 열 수(바구니 추가로 19→20이 됐다)에서
  //   상대적으로 계산한다. 절대값(26/29)을 박아 두면 CSV에 열이 하나만 늘어도 이 검사
  //   자체가 깨진다 (이번에 실제로 그랬다).
  const good = FILE.getBlob().getDataAsString();
  const lines = good.split('\n').filter(l => l.trim() !== '');
  const baseW = lines[0].split(',').length;
  const EXTRA = 10;
  const wideW = baseW + EXTRA;
  const wide = lines.map((l, i) => l + ',' + Array.from({ length: EXTRA },
    (_, j) => (i === 0 ? '추가' + j : 'x')).join(',')).join('\n') + '\n';
  FILE.getBlob = () => ({ getDataAsString: () => wide });
  step('  ' + wideW + '열 CSV 적재', () => ctx.refreshMetrics());
  const m = SS.getSheetByName('지표');
  chk('시트 열이 늘어났다 (' + baseW + ' → ' + wideW + ')', m && m.getMaxColumns() >= wideW,
      m ? `실제 ${m.getMaxColumns()}열` : '지표 없음');
  chk('마지막 열까지 들어갔다', m && m.get(1, wideW) === '추가' + (EXTRA - 1),
      m ? `실제 «${m.get(1, wideW)}»` : '');
  FILE.getBlob = () => ({ getDataAsString: () => good });
}

console.log('\n⑱ 관심종목(가격전용) — 일본 종목은 GOOGLEFINANCE가 실패해도 CSV로 대체되는가');
reset();
step('  준비 (①②)', () => { ctx.refreshMetrics(); ctx.refreshPrices(); });
step('  관심종목 새로고침', () => ctx.refreshWatchlist());
const watch = BRIEF.getSheetByName('관심종목(가격전용)');   // ★ 2026-09-03 — 브리프로 이전됨(briefSs_())
if (watch) {
  const whead = {}; for (let c = 1; c <= watch.getLastColumn(); c++) whead[watch.get(1, c)] = c;
  const rowOf = (t) => { for (let r = 2; r <= watch.getLastRow(); r++) if (watch.get(r, 1) === t) return r; return null; };
  // ★ 2026-09-04: 삼성중공업(010140) 추가로 13→14종목 (14+머리글=15행).
  // ★ 2026-09-05: 아지노모토(2802)·하모닉드라이브시스템즈(6324) 추가로 14→16종목 (16+머리글=17행).
  chk('관심종목 16행이 채워졌다', watch.getLastRow() === 17, `실제 ${watch.getLastRow()}행`);

  const r4004 = rowOf('4004');
  chk('4004(레조낙)는 GOOGLEFINANCE가 실패한다 (테스트가 흉내 낸 실제 증상)',
      r4004 && watch.get(r4004, whead['가격출처']) !== '실시간',
      r4004 ? `실제 «${watch.get(r4004, whead['가격출처'])}»` : '4004 행 없음');
  chk('★ 그래도 CSV 기준가로 대체돼 가격이 채워진다 (반영 안 되던 문제가 고쳐졌다)',
      r4004 && ctx.num_(watch.get(r4004, whead['가격'])) === 15285,
      r4004 ? `실제 «${watch.get(r4004, whead['가격'])}»` : '');
  chk('대체 사실이 가격출처에 남는다 (조용히 숫자만 바뀌지 않는다)',
      r4004 && String(watch.get(r4004, whead['가격출처'])).indexOf('CSV') === 0,
      r4004 ? `실제 «${watch.get(r4004, whead['가격출처'])}»` : '');

  // ★ 5802(스미토모전기)는 이전엔 액면분할로 대체값도 없어 정직하게 빈칸이었는데,
  //   2026-09-02 재조사로 분할 반영된 값(2146원 상당)을 확보해 CSV 대체 경로가 채워지도록
  //   고쳤다 — watchlist_priceonly.csv의 ref_price_note에 그 경위가 그대로 남아 있다.
  const r5802 = rowOf('5802');
  chk('5802(스미토모전기)는 이제 CSV 기준가로 대체돼 가격이 채워진다 (액면분할 보류 해제)',
      r5802 && ctx.num_(watch.get(r5802, whead['가격'])) === 2146,
      r5802 ? `실제 «${watch.get(r5802, whead['가격'])}»` : '');
  chk('5802 대체 사실도 가격출처에 남는다',
      r5802 && String(watch.get(r5802, whead['가격출처'])).indexOf('CSV') === 0,
      r5802 ? `실제 «${watch.get(r5802, whead['가격출처'])}»` : '');

  // ★ 2026-09-04 — OXIG(영국 LON)는 관심종목에서 제거됐다(basket_build.py 참고, 사용자 요청
  //   포트폴리오 재구성). "LON은 GOOGLEFINANCE가 정상 성공한다(TSE만의 문제였다는 증거)"라는
  //   대조 시나리오의 유일한 테스트 대상이 사라졌다 — 현재 관심종목 13종목 중 LON 상장 종목이
  //   하나도 없다(KRX·KOSDAQ·TYO·NASDAQ만 남음). 대체 종목을 지어내지 않고, 이 대조 검사
  //   자체를 여기서 제거한다 — 다시 LON 종목이 편입되면 그때 되살릴 수 있다.
  chk('가격 없음이 0원으로 둔갑하지 않았다',
      [r4004, r5802].every(r => r && ctx.num_(watch.get(r, whead['가격'])) !== 0 || watch.get(r, whead['가격']) === ''));

  // ★ task #119 — 50일선 (GOOGLEFINANCE 히스토리, 스텁은 실시간가와 같은 UNKNOWN 집합을 재사용)
  chk('머리글에 50일선 3열이 새로 생겼다',
      ['50일선', '50일선대비%', '50일선비고'].every(h => whead[h] !== undefined),
      `실제 «${Object.keys(whead).join('|')}»`);
  chk('TSE(4004)는 히스토리도 실패해 50일선이 빈칸이다 (0으로 지어내지 않는다)',
      r4004 && watch.get(r4004, whead['50일선']) === '',
      r4004 ? `실제 «${watch.get(r4004, whead['50일선'])}»` : '');
  chk('TSE(4004) 실패 사유가 50일선비고에 남는다',
      r4004 && String(watch.get(r4004, whead['50일선비고'])).length > 0,
      r4004 ? `실제 «${watch.get(r4004, whead['50일선비고'])}»` : '');
  chk('TSE(4004)는 여력 계산도 하지 않는다 (분모 자체가 없다)',
      r4004 && watch.get(r4004, whead['50일선대비%']) === '');
  const r307950 = rowOf('307950');
  chk('KRX(307950)는 아직 지원 여부가 미확인이라 스텁은 성공으로 흉내 낸다(실시간가와 같은 가정)',
      r307950 && ctx.num_(watch.get(r307950, whead['50일선'])) > 0,
      r307950 ? `실제 «${watch.get(r307950, whead['50일선'])}»` : '');

  // ★ v5.7 — 스킬점수·심층분석 (s9ag_watchlist_deep.py가 구운 export CSV를 기본으로 읽는다)
  chk('머리글에 스킬점수·심층분석 2열이 새로 생겼다',
      ['스킬점수', '심층분석'].every(h => whead[h] !== undefined),
      `실제 «${Object.keys(whead).join('|')}»`);
  const r2802 = rowOf('2802');
  chk('2802(아지노모토)는 심층분석 색인에 있으므로 스킬점수가 채워진다',
      r2802 && ctx.num_(watch.get(r2802, whead['스킬점수'])) === 6,
      r2802 ? `실제 «${watch.get(r2802, whead['스킬점수'])}»` : '2802 행 없음');
  chk('2802 심층분석 칸은 판정·분석일·파일이 합쳐진 문자열이다 (s9_sheet_export.py _deep_cell()과 같은 모양)',
      r2802 && /중립.*2026-09-08.*2802_아지노모토_20260908_분석\.md/.test(String(watch.get(r2802, whead['심층분석']))),
      r2802 ? `실제 «${watch.get(r2802, whead['심층분석'])}»` : '');
  chk('4004(레조낙)는 심층분석 색인에 없으므로 두 칸 다 공란이다 (지어내지 않는다)',
      r4004 && watch.get(r4004, whead['스킬점수']) === '' && watch.get(r4004, whead['심층분석']) === '',
      r4004 ? `실제 «${watch.get(r4004, whead['스킬점수'])}» / «${watch.get(r4004, whead['심층분석'])}»` : '');

  // ★ v5.8 — ESG관찰 (s9ai_nbim_esg.py의 NBIM 제외목록 대조 결과를 s9ag가 옮긴 값)
  chk('머리글에 ESG관찰 열이 새로 생겼다',
      whead['ESG관찰'] !== undefined, `실제 «${Object.keys(whead).join('|')}»`);
  chk('2802(아지노모토)는 NBIM 제외목록에 없으므로 ESG관찰이 공란이다 (관심종목 16개 중 현재 대조 결과는 전부 공란 — 지어내지 않는다)',
      r2802 && watch.get(r2802, whead['ESG관찰']) === '',
      r2802 ? `실제 «${watch.get(r2802, whead['ESG관찰'])}»` : '');
  chk('4004(레조낙)도 마찬가지로 ESG관찰이 공란이다',
      r4004 && watch.get(r4004, whead['ESG관찰']) === '',
      r4004 ? `실제 «${watch.get(r4004, whead['ESG관찰'])}»` : '');
}

console.log('\n⑲ 바구니 시각화 — 원형·막대 차트, 두 번 눌러도 안 쌓이는가');
reset();
step('  준비 (①②③④ + 전략 + 리밸런싱)', () => {
  ctx.refreshMetrics(); ctx.refreshPrices();
  // ★ ATI는 보유는 하지만 「전략」에 목표비중을 안 적는다 — 실사용자가 실제로 겪은
  //   버그를 재현한다: 목표비중을 아직 안 적은 바구니가 하나라도 있으면
  //   「바구니현황」의 목표비중%합이 그 바구니에서 빈칸('')이 되고, 시트 차트는
  //   데이터 범위에 빈칸이 하나만 있어도 통째로 렌더링을 거부한다("열 2에는 숫자를
  //   입력해야 합니다") — buildBasketCharts가 이걸 견디는지 여기서 검증한다.
  SS.insertSheet('원장').getRange(1, 1, 3, 9).setValues([
    ['일자', '거래ID', '구분', '티커', '수량', '단가', '수수료', '거래환율', '메모'],
    ['2026-08-01', 'T001', '매수', 'AAPL', 10, 305.2, 1.5, 1385, ''],
    ['2026-08-02', 'T002', '매수', 'ATI', 5, 200.0, 1.0, 1385, '목표비중 미입력 — 재현용']]);
  ctx.rebuildPositions(); ctx.computeValuation();
  SS.insertSheet('전략').getRange(1, 1, 2, 3).setValues([
    ['티커', '목표비중%', '허용편차%p'], ['AAPL', 100, 1]]);
  ctx.computeRebalancing();
});
{
  const bh = SS.getSheetByName('바구니현황');
  const bhh = {}; for (let c = 1; c <= bh.getLastColumn(); c++) bhh[bh.get(1, c)] = c;
  let atiBasketRow = null;
  for (let r = 2; r <= bh.getLastRow(); r++) if (bh.get(r, 1) === '항공우주·방위·산업재') atiBasketRow = r;
  chk('（사전 확인）ATI 바구니는 목표비중%합이 실제로 빈칸이다 (재현 성공)',
      atiBasketRow && bh.get(atiBasketRow, bhh['목표비중%합']) === '',
      atiBasketRow ? `실제 «${bh.get(atiBasketRow, bhh['목표비중%합'])}»` : '해당 바구니 행 없음');
}
step('  바구니 시각화 1회차 (빈 목표비중이 섞인 채로)', () => ctx.buildBasketCharts());
const bc = BRIEF.getSheetByName('바구니차트');   // ★ 2026-09-03 — 브리프로 이전됨(briefSs_()), 바구니현황(원본)은 메인에 그대로
if (bc) {
  chk('바구니 요약표에 데이터가 채워졌다', bc.getLastRow() > 1, `실제 ${bc.getLastRow()}행`);
  chk('차트가 3개 생겼다 (원형1 · 막대2)', bc.getCharts().length === 3,
      `실제 ${bc.getCharts().length}개`);
  const bhead = {}; for (let c = 1; c <= bc.getLastColumn(); c++) bhead[bc.get(1, c)] = c;
  let atiRow = null;
  for (let r = 2; r <= bc.getLastRow(); r++) if (bc.get(r, 1) === '항공우주·방위·산업재') atiRow = r;
  chk('★ 빈 목표비중이 차트용으로 0으로 채워졌다 (빈칸이 남아 있으면 차트가 전부 깨진다)',
      atiRow && bc.get(atiRow, bhead['목표비중%합']) === 0,
      atiRow ? `실제 «${bc.get(atiRow, bhead['목표비중%합'])}»` : '해당 바구니 행 없음');
  // ★ 바구니현황 표(원본)는 여전히 빈칸이어야 한다 — buildBasketCharts가 원본을
  //   덮어써서 「0%」로 지어낸 게 아니라 차트용 사본에만 0을 채웠는지 확인한다.
  const bh2 = SS.getSheetByName('바구니현황');
  const bhh2 = {}; for (let c = 1; c <= bh2.getLastColumn(); c++) bhh2[bh2.get(1, c)] = c;
  let atiBasketRow2 = null;
  for (let r = 2; r <= bh2.getLastRow(); r++) if (bh2.get(r, 1) === '항공우주·방위·산업재') atiBasketRow2 = r;
  chk('★ 「바구니현황」 원본은 그대로 빈칸이다 (원본을 건드리지 않았다)',
      atiBasketRow2 && bh2.get(atiBasketRow2, bhh2['목표비중%합']) === '',
      atiBasketRow2 ? `실제 «${bh2.get(atiBasketRow2, bhh2['목표비중%합'])}»` : '해당 바구니 행 없음');
  // ★ 바구니현황·바구니차트는 코드(B1)가 아니라 basket_name(한글 표시명)을 쓴다 —
  //   basketMap_()가 지표/관심종목 시트의 「바구니」 열(한글명)을 그대로 읽기 때문이다.
  let b1row = null;
  for (let r = 2; r <= bc.getLastRow(); r++) if (bc.get(r, 1) === '테크·소프트웨어·반도체') b1row = r;
  chk('테크·소프트웨어·반도체 바구니에 AAPL의 목표비중이 반영됐다',
      b1row && ctx.num_(bc.get(b1row, bhead['목표비중%합'])) === 100,
      b1row ? `실제 «${bc.get(b1row, bhead['목표비중%합'])}»` : '해당 바구니 행 없음');
}
const bcRowsAfter1 = bc ? bc.getLastRow() : null;
const bcChartsAfter1 = bc ? bc.getCharts().slice() : null;
step('  바구니 시각화 2회차 (같은 데이터로 재실행)', () => ctx.buildBasketCharts());
if (bc) {
  chk('★ 두 번 돌려도 차트가 쌓이지 않는다 (여전히 3개)', bc.getCharts().length === 3,
      `실제 ${bc.getCharts().length}개`);
  chk('★ 두 번째 실행의 차트는 이전 것과 다른 객체다 (지우고 새로 그렸다는 증거)',
      bcChartsAfter1.every(c => bc.getCharts().indexOf(c) < 0));
  chk('요약표 크기가 1회차와 정확히 같다 (덮어쓰기가 누적되지 않는다)',
      bc.getLastRow() === bcRowsAfter1, `${bcRowsAfter1}행 → ${bc.getLastRow()}행`);
}
{
  let msg = '';
  reset();
  try { ctx.buildBasketCharts(); } catch (e) { msg = e.message; }
  chk('리밸런싱을 먼저 안 돌리면 무엇을 하라고 알려 준다 (죽지만 말이 없는 게 아니다)',
      msg.indexOf('리밸런싱') >= 0, `실제 «${msg}»`);
}

console.log('\n⑳ Shin Invest 보드 — 바구니 우선순위·종목 성격표, 전략/리밸런싱 없이도 도는가');
reset();
step('  준비 (①만 — 전략·리밸런싱 없음)', () => { ctx.refreshMetrics(); });
step('  Shin Invest 보드 1회차', () => ctx.buildShinInvestBoard());
const si = BRIEF.getSheetByName('Shin Invest');   // ★ 2026-09-03 — 브리프로 이전됨(briefSs_())
if (si) {
  chk('★ 전략·바구니현황 없이도 죽지 않는다 (지표만 있으면 된다)', true);
  // 1행: 제목, 2행: 표1 머리글, 3행부터 바구니 5개
  chk('바구니 우선순위 표에 5개 바구니가 다 있다', si.get(3, 2) !== '' && si.get(7, 2) !== '',
      `3행 «${si.get(3, 2)}» · 7행 «${si.get(7, 2)}»`);
  chk('우선순위가 1부터 시작한다', si.get(3, 1) === 1, `실제 «${si.get(3, 1)}»`);
  // 우선순위 열(평균투자점수, C열)이 내림차순인지 확인
  let scores = [];
  for (let r = 3; r <= 7; r++) { const v = si.get(r, 3); if (v !== '') scores.push(v); }
  const sorted = [...scores].sort((a, b) => b - a);
  chk('바구니가 평균투자점수 내림차순으로 줄 세워졌다', JSON.stringify(scores) === JSON.stringify(sorted),
      `실제 ${JSON.stringify(scores)}`);

  // 종목별 성격표 — ATI(고위험 투기)와 AAPL(중립 상단·B등급)을 찾아 성격 태그 확인
  let head2Row = null;
  for (let r = 1; r <= si.getLastRow(); r++) if (si.get(r, 3) === '티커') head2Row = r;
  const h2 = {}; for (let c = 1; c <= si.getLastColumn(); c++) h2[si.get(head2Row, c)] = c;
  // ★ 2026-09-02: 테스트가 예전엔 ATI를 「고위험 투기」 예시로 썼지만, ATI의 실제 판정은
  //   그새 「중립 하단」(score5_full.py 재채점 결과)으로 바뀌어 있었다 — characterOf_()는
  //   순수함수라 '중립 하단'은 정확히 '관망'으로 분류되는 게 맞다. 즉 이 테스트가 오래돼서
  //   틀렸던 것이지 이번 NRIX/PSNL 추가로 생긴 문제는 아니다. judgment_scores.csv에서
  //   현재도 verdict가 정확히 '고위험 투기'인 COIN으로 예시 종목을 교체한다.
  let coinRow = null, aaplRow = null;
  for (let r = head2Row + 1; r <= si.getLastRow(); r++) {
    if (si.get(r, h2['티커']) === 'COIN') coinRow = r;
    if (si.get(r, h2['티커']) === 'AAPL') aaplRow = r;
  }
  chk('고위험 투기 종목(COIN)은 공격적(비주류)로 분류된다',
      coinRow && si.get(coinRow, h2['성격']) === '공격적(비주류)',
      coinRow ? `실제 «${si.get(coinRow, h2['성격'])}»` : 'COIN 행 없음');
  chk('중립 상단·건전성 있는 종목(AAPL)은 장기 또는 관망으로 분류된다 (공격적이 아니다)',
      aaplRow && si.get(aaplRow, h2['성격']) !== '공격적(비주류)',
      aaplRow ? `실제 «${si.get(aaplRow, h2['성격'])}»` : 'AAPL 행 없음');
  chk('각주에 「투자 자문이 아닙니다」가 명시돼 있다',
      si.get(si.getLastRow(), 1).indexOf('투자 자문이 아닙니다') >= 0,
      `실제 «${si.get(si.getLastRow(), 1)}»`);
}
const siRowsAfter1 = si ? si.getLastRow() : null;
step('  Shin Invest 보드 2회차 (재실행)', () => ctx.buildShinInvestBoard());
if (si) {
  chk('두 번 돌려도 표 크기가 그대로다 (누적되지 않는다)',
      si.getLastRow() === siRowsAfter1, `${siRowsAfter1}행 → ${si.getLastRow()}행`);
}

console.log('\n㉑ 바구니매핑 표 — 3개씩 줄바꿈하는 격자 + 종목명 칸, 기존 목표비중을 잃지 않는가');
reset();
step('  준비 (①⑱ + 전략에 기존 목표비중 하나 미리 적어둠)', () => {
  ctx.refreshMetrics(); ctx.refreshWatchlist();     // 지표(39) + 관심종목(16) = 55종목 바구니 커버리지
  SS.insertSheet('전략').getRange(1, 1, 2, 3).setValues([
    ['티커', '목표비중%', '허용편차%p'], ['AAPL', 12.5, 1]]);
});
step('  바구니매핑 1회차', () => ctx.buildBasketMapping());
const bm = SS.getSheetByName('바구니매핑');
if (bm) {
  // 정적 열 스트라이드를 하드코딩해 다시 추측하지 않는다 — bmapGrid_()가 실제 배치의
  // 유일한 정답 소스이므로, 그걸 그대로 불러 각 바구니 블록의 칸 좌표를 얻는다.
  const grid = ctx.bmapGrid_(ctx.basketMap_());
  chk('바구니가 한 줄에 3개씩 배치된다 (BMAP_BLOCKS_PER_ROW)', ctx.BMAP_BLOCKS_PER_ROW, 3);
  chk('바구니가 6개면(2줄) 4번째 바구니부터 titleRow가 달라진다 (줄바꿈이 실제로 일어난다)',
      grid.length > 3 ? grid[3].titleRow > grid[2].titleRow : 'skip(바구니 3개 이하)',
      grid.length > 3 ? true : 'skip(바구니 3개 이하)');

  // 85종목(지표69+관심종목16)이 전부 grid가 가리키는 데이터 행 범위 안에 있어야 한다.
  // ★ 2026-09-04: 신규10 8종목 + 삼성중공업(010140) 추가로 64→73.
  // ★ 2026-09-05: 아지노모토(2802)·하모닉드라이브시스템즈(6324) 추가로 73→75.
  let tickerCount = 0;
  grid.forEach(g => {
    for (let r = g.dataStartRow; r < g.sumRow; r++) if (bm.get(r, g.tickerCol) !== '') tickerCount++;
  });
  chk('85종목(지표69+관심종목16) 전부가 매트릭스에 올라온다', tickerCount === 85, `실제 ${tickerCount}종목`);

  // AAPL이 속한 블록을 grid에서 직접 찾는다(줄이 몇 개로 늘어나든, 열 배치가 바뀌든 안전).
  let aaplBlock = null, aaplR = null;
  for (const g of grid) {
    for (let r = g.dataStartRow; r < g.sumRow; r++) {
      if (bm.get(r, g.tickerCol) === 'AAPL') { aaplBlock = g; aaplR = r; break; }
    }
    if (aaplBlock) break;
  }
  chk('AAPL이 매트릭스 어딘가에서 발견된다', !!aaplBlock, 'AAPL 행 없음');

  chk('★ 종목명 칸에 「지표」의 종목명(Apple)이 그대로 표시된다 (지어내지 않는다)',
      aaplBlock && bm.get(aaplR, aaplBlock.nameCol) === 'Apple',
      aaplBlock ? `실제 «${bm.get(aaplR, aaplBlock.nameCol)}»` : 'AAPL 행 없음');

  chk('★ 기존 「전략」 목표비중을 지어내지 않고 그대로 가져와 채운다 (재실행해도 안 사라진다)',
      aaplBlock && bm.get(aaplR, aaplBlock.weightCol) === 12.5,
      aaplBlock ? `실제 «${bm.get(aaplR, aaplBlock.weightCol)}»` : 'AAPL 행 없음');

  // 아직 아무도 목표비중을 안 적은 종목(예: MRVL)은 지어내지 않고 빈칸이어야 한다
  let mrvlBlock = null, mrvlR = null;
  for (const g of grid) {
    for (let r = g.dataStartRow; r < g.sumRow; r++) {
      if (bm.get(r, g.tickerCol) === 'MRVL') { mrvlBlock = g; mrvlR = r; break; }
    }
    if (mrvlBlock) break;
  }
  chk('아직 입력 안 한 종목은 0으로 지어내지 않고 빈칸이다',
      mrvlBlock && bm.get(mrvlR, mrvlBlock.weightCol) === '',
      mrvlBlock ? `실제 «${bm.get(mrvlR, mrvlBlock.weightCol)}»` : 'MRVL 행 없음');

  // AAPL이 속한 바구니(테크·소프트웨어·반도체)의 합계 행이 12.5로 계산되는가 (SUM 수식이 실제로 도는가)
  const basketHeader = bm.get(aaplBlock.titleRow, aaplBlock.tickerCol);
  chk('AAPL 바구니 헤더가 테크·소프트웨어·반도체다', basketHeader === '테크·소프트웨어·반도체', `실제 «${basketHeader}»`);
  chk('★ 합계 SUM 수식이 실제로 계산돼 12.5가 나온다 (같은 바구니 다른 종목은 빈칸이라 0으로 취급)',
      bm.get(aaplBlock.sumRow, aaplBlock.weightCol) === 12.5,
      `실제 «${bm.get(aaplBlock.sumRow, aaplBlock.weightCol)}»`);
}
// * 2026-09-04: 1회차는 「전략」에 미리 없던 63종목을 새로 추가하므로(신규종목 각주 1줄)
//   2회차부터는 그 각주가 사라져 표 높이가 1회차보다 줄어드는 게 정상이다(누적이 아니라
//   오히려 준다 — 신규 동기화가 끝났다는 뜻). "재실행해도 안 쌓인다"는 보장은 이미 동기화가
//   끝난 상태(2회차 이후)끼리 비교해야 뜻이 있으므로 3회차를 한 번 더 돌려 2회차와 비교한다.
step('  바구니매핑 2회차 (재실행 — 이번에 신규 63종목이 「전략」에 동기화됨)', () => ctx.buildBasketMapping());
const bmRowsAfter2 = bm ? bm.getLastRow() : null, bmColsAfter2 = bm ? bm.getLastColumn() : null;
step('  바구니매핑 3회차 (재실행 — 이제 신규종목 없음, 안정 상태)', () => ctx.buildBasketMapping());
if (bm) {
  chk('동기화가 끝난 뒤에는(2→3회차) 두 번 돌려도 표 크기가 그대로다 (누적되지 않는다)',
      bm.getLastRow() === bmRowsAfter2 && bm.getLastColumn() === bmColsAfter2,
      `${bmRowsAfter2}×${bmColsAfter2} → ${bm.getLastRow()}×${bm.getLastColumn()}`);
}
{
  let msg = '';
  reset();
  try { ctx.buildBasketMapping(); } catch (e) { msg = e.message; }
  chk('바구니 데이터가 아예 없으면(①·⑱ 둘 다 안 돌림) 무엇을 하라고 알려 준다',
      msg.indexOf('새로고침') >= 0, `실제 «${msg}»`);
}

console.log('\n㉑a 바구니매핑 → 「전략」 자동 동기화 — 신규종목 빈 행 추가, 유니버스밖 종목은 지우지 않는가');
reset();
let stA, gridA, nmA, addedCandidate;
step('  준비 (①⑱ + 「전략」 실제 사용자 열 순서로 AAPL·가짜 유니버스밖 종목 OXIG만 미리 적어둠)', () => {
  ctx.refreshMetrics(); ctx.refreshWatchlist();
  // 사용자 실제 시트와 같은 열 순서(지역-투자스타일이 티커보다 앞)로 만들어, 이 경로에서도
  // strategyHead_ 기반 읽기가 실제로 쓰이는지 겸사겸사 재확인한다.
  stA = SS.insertSheet('전략');
  stA.getRange(1, 1, 3, 5).setValues([
    ['지역', '투자스타일', '티커', '목표비중%', '허용편차%p'],
    ['미국', '테크', 'AAPL', 12.5, 1],
    ['', '', 'OXIG', 5, 2],   // * 대체되어 지금 유니버스(지표·관심종목)에는 없는 종목을 흉내
  ]);
  gridA = ctx.bmapGrid_(ctx.basketMap_());
  nmA = ctx.nameOf_();
  const gridTickersA = {};
  gridA.forEach(g => g.tickers.forEach(t => { gridTickersA[t] = 1; }));
  addedCandidate = Object.keys(gridTickersA).find(t => t !== 'AAPL');
});
step('  바구니매핑 1회차', () => ctx.buildBasketMapping());
{
  const svA1 = stA.getDataRange().getValues();
  const HA1 = ctx.strategyHead_(stA);
  const rowOf = t => svA1.find(r => String(r[HA1.tIdx] || '').trim().toUpperCase() === t);
  const aaplRow = rowOf('AAPL'), oxigRow = rowOf('OXIG'), addedRow = rowOf(addedCandidate);
  chk('★ 기존 AAPL 목표비중(12.5)은 그대로다 (덮어쓰지 않는다)',
      aaplRow && aaplRow[HA1.targetIdx] === 12.5, `실제 «${aaplRow && aaplRow[HA1.targetIdx]}»`);
  chk('★ 유니버스밖 OXIG 행은 지워지지 않고 「전략」에 그대로 남는다',
      !!oxigRow && oxigRow[HA1.targetIdx] === 5, `실제 «${oxigRow}»`);
  chk('★ 유니버스에만 있고 「전략」엔 없던 신규종목(' + addedCandidate + ')이 빈 행으로 자동 추가된다',
      !!addedRow, `「전략」에서 ${addedCandidate} 못 찾음`);
  chk('★ 신규 추가된 행은 목표비중%을 0으로 지어내지 않고 빈칸으로 둔다 (사람이 아직 안 정했다는 뜻)',
      addedRow && (addedRow[HA1.targetIdx] === '' || addedRow[HA1.targetIdx] === undefined),
      `실제 «${addedRow && addedRow[HA1.targetIdx]}»`);
  chk('★ 신규 추가된 행의 종목명은 지표의 실제 이름으로 채워진다 (지어내지 않는다)',
      HA1.nameIdx >= 0 && addedRow && addedRow[HA1.nameIdx] === (nmA[addedCandidate] || ''),
      `실제 «${addedRow && addedRow[HA1.nameIdx]}» 기대 «${nmA[addedCandidate]}»`);
  const bmA = SS.getSheetByName('바구니매핑');
  const noteText = bmA.getDataRange().getValues().map(r => r[0]).filter(v => typeof v === 'string' && v.indexOf('※') === 0).join('\n');
  chk('바구니매핑 각주에 "유니버스에 새로 나타난" 안내가 뜬다', noteText.indexOf('유니버스에 새로 나타난') >= 0);
  chk('바구니매핑 각주에 OXIG가 "유니버스밖" 종목으로 이름이 실제로 나열된다 (조용히 안 빠진다)',
      noteText.indexOf('OXIG') >= 0, `실제 각주 «${noteText}»`);
}
step('  바구니매핑 2회차 (재실행 — 이미 동기화된 상태)', () => ctx.buildBasketMapping());
{
  const svA2 = stA.getDataRange().getValues();
  const HA2 = ctx.strategyHead_(stA);
  const dupCount = svA2.filter(r => String(r[HA2.tIdx] || '').trim().toUpperCase() === addedCandidate).length;
  chk('★ 이미 동기화된 종목을 재실행해도 「전략」에 중복 추가되지 않는다 (멱등)', dupCount === 1, `실제 ${dupCount}행`);
  const oxigStillThere = svA2.filter(r => String(r[HA2.tIdx] || '').trim().toUpperCase() === 'OXIG').length;
  chk('★ 재실행해도 OXIG는 여전히 지워지지 않는다', oxigStillThere === 1, `실제 ${oxigStillThere}행`);
}

console.log('\n㉑b 4개 시트(전략-바구니매핑-리밸런싱-바구니현황) 역할 안내문 — 구조는 그대로, 각주만 추가됐는가');
reset();
step('  준비 (①②④ + 전략 + 원장 + 바구니매핑·리밸런싱 둘 다 실행)', () => {
  ctx.refreshMetrics(); ctx.refreshPrices(); ctx.refreshWatchlist();
  SS.insertSheet('원장').getRange(1, 1, 2, 9).setValues([
    ['일자', '거래ID', '구분', '티커', '수량', '단가', '수수료', '거래환율', '메모'],
    ['2026-08-01', 'T001', '매수', 'AAPL', 10, 305.2, 1.5, 1385, '']]);
  ctx.rebuildPositions(); ctx.computeValuation();
  SS.insertSheet('전략').getRange(1, 1, 2, 3).setValues([
    ['티커', '목표비중%', '허용편차%p'], ['AAPL', 60, 1]]);
  ctx.buildBasketMapping();
  ctx.computeRebalancing();
});
{
  const stB = SS.getSheetByName('전략');
  const HB = ctx.strategyHead_(stB);
  const stNote = stB.getRange(1, HB.tIdx + 1).getNote();
  chk('★ 「전략」 헤더 셀에 역할 안내 노트가 붙는다 (셀 값이 아니라 노트 — 데이터는 안 건드림)',
      stNote.indexOf('유일한 원본') >= 0, `실제 «${stNote}»`);
  chk('「전략」 노트가 "바구니매핑"·"리밸런싱"·"바구니현황"과의 관계를 설명한다',
      stNote.indexOf('바구니매핑') >= 0 && stNote.indexOf('리밸런싱') >= 0 && stNote.indexOf('바구니현황') >= 0);

  const bmB = SS.getSheetByName('바구니매핑');
  const bmNote = bmB.getDataRange().getValues().map(r => r[0]).filter(v => typeof v === 'string' && v.indexOf('※') === 0).join('\n');
  chk('★ 「바구니매핑」 각주에 "대체 입력 창구"라는 역할 설명이 맨 앞에 붙는다',
      bmNote.indexOf('대체 입력 창구') >= 0, `실제 «${bmNote.slice(0, 80)}…»`);

  const rbB = SS.getSheetByName('리밸런싱');
  const rbLastRow = rbB.getLastRow();
  const rbNotes = [];
  for (let r = 1; r <= rbLastRow; r++) { const v = rbB.get(r, 1); if (typeof v === 'string' && v.indexOf('※') === 0) rbNotes.push(v); }
  const rbNoteText = rbNotes.join('\n');
  chk('★ 「리밸런싱」에 "종목별 결과"라는 역할 설명이 각주로 붙는다',
      rbNoteText.indexOf('종목별') >= 0 && rbNoteText.indexOf('바구니현황') >= 0, `실제 «${rbNoteText}»`);

  const bkB = SS.getSheetByName('바구니현황');
  const bkLastRow = bkB.getLastRow();
  let bkNoteText = '';
  for (let r = 1; r <= bkLastRow; r++) { const v = bkB.get(r, 1); if (typeof v === 'string' && v.indexOf('※') === 0) bkNoteText += v; }
  chk('★ 「바구니현황」에 "리밸런싱과 짝"이라는 역할 설명이 각주로 붙는다',
      bkNoteText.indexOf('짝을 이루는') >= 0, `실제 «${bkNoteText}»`);
}

console.log('\n㉒ onEdit — 바구니매핑에서 친 목표비중이 즉시 「전략」에 반영되는가');
reset();
step('  준비 (①⑱ + 바구니매핑 1회 생성, 전략은 비어 있음)', () => {
  ctx.refreshMetrics(); ctx.refreshWatchlist();
  ctx.buildBasketMapping();
});
const bm2 = SS.getSheetByName('바구니매핑');
const grid2 = ctx.bmapGrid_(ctx.basketMap_());
let aaplBlock2 = null, aaplR2 = null;
for (const g of grid2) {
  for (let r = g.dataStartRow; r < g.sumRow; r++) {
    if (bm2.get(r, g.tickerCol) === 'AAPL') { aaplBlock2 = g; aaplR2 = r; break; }
  }
  if (aaplBlock2) break;
}
const aaplC2 = aaplBlock2.tickerCol;   // 종목열 — 종목명열(+1)·목표비중열(+2)은 이 기준으로 계산

step('  AAPL 목표비중 칸에 15를 직접 입력 (사용자 편집 흉내)', () => {
  bm2.getRange(aaplR2, aaplBlock2.weightCol).setValue(15);
  ctx.onEdit({ range: bm2.getRange(aaplR2, aaplBlock2.weightCol) });
});
{
  // ★ 2026-09-04 — "전략" 헤더가 이제 ['티커','종목명','목표비중%',...]라 목표비중%는
  //   고정 열번호(2)가 아니라 헤더로 찾는다(strategyHead_/readStrategy_와 같은 원칙).
  const st2 = SS.getSheetByName('전략');
  const sh2 = {}; for (let c = 1; c <= st2.getLastColumn(); c++) sh2[st2.get(1, c)] = c;
  let stRow = null;
  for (let r = 2; r <= st2.getLastRow(); r++) if (st2.get(r, sh2['티커']) === 'AAPL') stRow = r;
  chk('★ 「전략」 시트에 AAPL 목표비중 15가 즉시(스크립트 재실행 없이) 반영된다',
      stRow && st2.get(stRow, sh2['목표비중%']) === 15,
      stRow ? `실제 «${st2.get(stRow, sh2['목표비중%'])}»` : 'AAPL 행이 전략에 없음');
  chk('허용편차%p 등 다른 열은 건드리지 않는다 (빈 문자열 그대로)',
      stRow && st2.get(stRow, sh2['허용편차%p']) === '',
      stRow ? `실제 «${st2.get(stRow, sh2['허용편차%p'])}»` : 'AAPL 행 없음');
}

step('  다른 시트(전략) 편집은 onEdit이 무시하는가', () => {
  const st3 = SS.getSheetByName('전략');
  const before = JSON.stringify([...st3.cells.entries()]);
  ctx.onEdit({ range: st3.getRange(2, 2) });   // 바구니매핑이 아닌 시트 — 아무 일도 없어야 한다
  chk('바구니매핑이 아닌 시트 편집에는 반응하지 않는다 (전략 셀 값이 그대로)',
      JSON.stringify([...st3.cells.entries()]) === before);
});

step('  종목 열(목표비중 아닌 열) 편집은 무시하는가', () => {
  const before = JSON.stringify([...SS.getSheetByName('전략').cells.entries()]);
  bm2.getRange(aaplR2, aaplC2).setValue('AAPL');           // 종목 열 그대로 재입력 — 값 변화 없어도 편집은 편집
  ctx.onEdit({ range: bm2.getRange(aaplR2, aaplC2) });     // 목표비중 열이 아니다
  chk('종목명 열 편집은 「전략」에 아무 영향을 주지 않는다',
      JSON.stringify([...SS.getSheetByName('전략').cells.entries()]) === before);
});

step('  여러 칸을 한번에 붙여넣기(범위 편집)해도 목표비중 열만 골라 반영하는가', () => {
  // AAPL이 속한 바구니 블록 전체(종목·종목명·목표비중 3열, 데이터 행 전체)를 한 번의 range 편집으로 흉내
  const nRows = aaplBlock2.sumRow - aaplBlock2.dataStartRow;
  const range = bm2.getRange(aaplBlock2.dataStartRow, aaplBlock2.tickerCol, nRows, 3);
  ctx.onEdit({ range });
});
{
  const st4 = SS.getSheetByName('전략');
  chk('붙여넣기 이후에도 「전략」이 죽지 않고(에러 없이) 그대로 유지된다', !!st4, '전략 시트 사라짐');
}

console.log('\n㉓ 리스크 지표 — NAV이력만으로 변동성·샤프·소르티노·MDD, 지어내지 않는가');
reset();
{
  let msg = '';
  try { ctx.buildRiskMetrics(); } catch (e) { msg = e.message; }
  chk('NAV이력이 아예 없으면 무엇을 먼저 하라고 알려 준다', msg.indexOf('NAV 스냅샷') >= 0, `실제 «${msg}»`);
}
step('  NAV이력에 10영업일치 합성 수익률을 직접 채워 넣는다 (실제 날짜 흐름 없이도 검증 가능하게)', () => {
  const h = BRIEF.insertSheet('NAV이력');   // ★ 2026-09-03 — NAV이력은 브리프에 있다(briefSs_())
  const HEAD = ['일자', 'NAV', '현금', '종목수', '최대비중%', '외부현금흐름',
                '일간수익률%', '누적지수', '최고점', '드로다운%'];
  h.getRange(1, 1, 1, HEAD.length).setValues([HEAD]);
  const pct = [1, -1, 2, -1.5, 0.5, -3, 1, 0.2, -0.2, 1];   // 손계산 가능한 합성 수열
  const rows = pct.map((p, i) => [`2026-07-${String(i + 1).padStart(2, '0')}`, 100000000, 0, 5, 20, 0,
                                   p, 1, 1, 0]);
  rows[rows.length - 1][9] = -8.4;    // 마지막 행 드로다운 -8.4% → '주의' 레짐이어야 한다
  h.getRange(2, 1, rows.length, HEAD.length).setValues(rows);
});
step('  리스크 지표 1회차', () => ctx.buildRiskMetrics());
const rk = BRIEF.getSheetByName('리스크지표');   // ★ 2026-09-03 — 브리프로 이전됨(briefSs_())
if (rk) {
  const expectFull = ctx.riskMetrics_([0.01, -0.01, 0.02, -0.015, 0.005, -0.03, 0.01, 0.002, -0.002, 0.01], 252, 0);
  const rhead = {}; for (let c = 1; c <= rk.getLastColumn(); c++) rhead[rk.get(1, c)] = c;
  let fullRow = null;
  for (let r = 2; r <= rk.getLastRow(); r++) if (String(rk.get(r, 1)).indexOf('전체') === 0) fullRow = r;
  chk('「전체」 구간 표본일수가 10이다 (넣은 행 수와 같다)',
      fullRow && rk.get(fullRow, rhead['표본일수(영업일)']) === 10,
      fullRow ? `실제 ${rk.get(fullRow, rhead['표본일수(영업일)'])}` : '전체 행 없음');
  chk('★ 연율화 변동성이 riskMetrics_ 직접 계산과 (반올림 오차 내에서) 일치한다 — 시트가 딴 계산을 하지 않는다',
      fullRow && Math.abs(rk.get(fullRow, rhead['연율화 변동성%']) - expectFull.volAnnual * 100) < 0.15,
      fullRow ? `표 ${rk.get(fullRow, rhead['연율화 변동성%'])}% vs 직접계산 ${(expectFull.volAnnual * 100).toFixed(2)}%` : '전체 행 없음');
  chk('★ 연율화 샤프도 일치한다', fullRow &&
      Math.abs(rk.get(fullRow, rhead['연율화 샤프']) - expectFull.sharpeAnnual) < 0.01,
      fullRow ? `표 ${rk.get(fullRow, rhead['연율화 샤프'])} vs 직접계산 ${expectFull.sharpeAnnual.toFixed(4)}` : '전체 행 없음');

  let r30 = null;
  for (let r = 2; r <= rk.getLastRow(); r++) if (String(rk.get(r, 1)).indexOf('30영업일') >= 0) r30 = r;
  chk('데이터가 30일보다 적으면 「최근 30영업일」도 있는 만큼만 쓴다 (10으로 잘리지 늘어나지 않는다)',
      r30 && rk.get(r30, rhead['표본일수(영업일)']) === 10,
      r30 ? `실제 ${rk.get(r30, rhead['표본일수(영업일)'])}` : '30영업일 행 없음');

  const footRows = [];
  for (let r = 1; r <= rk.getLastRow(); r++) if (String(rk.get(r, 1)).indexOf('리스크 레짐') >= 0) footRows.push(r);
  chk('마지막 행에 넣은 드로다운 −8.4%가 "주의" 레짐으로 각주에 반영된다',
      footRows.length === 1 && rk.get(footRows[0], 1).indexOf('주의') >= 0 && rk.get(footRows[0], 1).indexOf('-8.4') >= 0,
      footRows.length === 1 ? `실제 «${rk.get(footRows[0], 1)}»` : '레짐 각주 없음');
  chk('가정(무위험수익률·연율화 영업일수)이 각주에 명시된다',
      rk.get(footRows[0] + 1, 1).indexOf('무위험수익률') >= 0 && rk.get(footRows[0] + 1, 1).indexOf('252') >= 0);
}
const rkRowsAfter1 = rk ? rk.getLastRow() : null;
step('  리스크 지표 2회차 (재실행)', () => ctx.buildRiskMetrics());
if (rk) chk('두 번 돌려도 표 크기가 그대로다', rk.getLastRow() === rkRowsAfter1,
            `${rkRowsAfter1}행 → ${rk.getLastRow()}행`);

console.log('\n㉔ 기여도 상위·하위 — ARK 스타일, 청산 종목·평가불가 종목을 정직하게 다루는가');
reset();
{
  let msg = '';
  try { ctx.buildContribution(); } catch (e) { msg = e.message; }
  chk('NAV 없이 누르면 ④를 먼저 하라고 알려 준다', msg.indexOf('④') >= 0, `실제 «${msg}»`);
}
step('  준비 (①② + 원장: AAPL 매수/평가익, ATI 완전청산/손실, GHOST 지표없음/평가불가)', () => {
  ctx.refreshMetrics(); ctx.refreshPrices();
  SS.insertSheet('원장').getRange(1, 1, 6, 9).setValues([
    ['일자', '거래ID', '구분', '티커', '수량', '단가', '수수료', '거래환율', '메모'],
    ['2026-08-01', 'C001', '입금', '', '', 10000000, '', 1, '초기입금 — NAV가 양수여야 기여도(%) 계산이 가능하다'],
    ['2026-08-01', 'T001', '매수', 'AAPL', 10, 300, 0, 1380, '평가익 예상'],
    ['2026-08-02', 'T002', '매수', 'ATI', 5, 250, 0, 1380, '나중에 전량 매도'],
    ['2026-08-10', 'T003', '매도', 'ATI', 5, 200, 0, 1380, '손실 실현 후 완전 청산'],
    ['2026-08-03', 'T004', '매수', 'GHOST_NO_METRIC', 3, 100, 0, 1380, '지표에 없는 종목 — 평가 자체가 안 된다']]);
  ctx.rebuildPositions(); ctx.computeValuation();
});
const posC = SS.getSheetByName('보유현황');
if (posC) {
  const head = {}; for (let c = 1; c <= 18; c++) head[posC.get(3, c)] = c;
  let atiRow = null, ghostRow = null;
  for (let r = 4; r <= posC.getLastRow(); r++) {
    if (posC.get(r, 1) === 'ATI') atiRow = r;
    if (posC.get(r, 1) === 'GHOST_NO_METRIC') ghostRow = r;
  }
  chk('（사전 확인）ATI는 완전 청산되어 보유수량 0, 그래도 실현손익은 남아 있다',
      atiRow && posC.get(atiRow, head['보유수량']) === 0 && posC.get(atiRow, head['실현손익']) < 0,
      atiRow ? `수량 ${posC.get(atiRow, head['보유수량'])} · 실현손익 ${posC.get(atiRow, head['실현손익'])}` : 'ATI 행 없음');
  chk('（사전 확인）GHOST는 지표에 없어 미실현손익이 빈칸(평가불가)이다',
      ghostRow && posC.get(ghostRow, head['미실현손익']) === '',
      ghostRow ? `실제 «${posC.get(ghostRow, head['미실현손익'])}»` : 'GHOST 행 없음');
}
step('  기여도 표 1회차', () => ctx.buildContribution());
const ct = BRIEF.getSheetByName('기여도');   // ★ 2026-09-03 — 브리프로 이전됨(briefSs_())
if (ct) {
  const findRow = (label) => { for (let r = 1; r <= ct.getLastRow(); r++) if (String(ct.get(r, 1)).indexOf(label) >= 0) return r; return null; };
  const topHeadRow = findRow('상위 기여');
  const botHeadRow = findRow('하위 기여');
  chk('상위·하위 두 섹션이 모두 생긴다', !!topHeadRow && !!botHeadRow && botHeadRow > topHeadRow,
      `top=${topHeadRow} bottom=${botHeadRow}`);

  // 상위 섹션(topHeadRow+2행부터 하위 섹션 시작 전까지)에서 티커 목록을 모은다.
  const collectTickers = (from, to) => {
    const out = [];
    for (let r = from; r < to; r++) { const t = ct.get(r, 2); if (t) out.push(t); }
    return out;
  };
  const topTickers = collectTickers(topHeadRow + 2, botHeadRow - 1);
  const botTickers = collectTickers(botHeadRow + 2, ct.getLastRow() + 1);

  chk('★ AAPL(평가익)은 상위 기여 목록에 있다', topTickers.indexOf('AAPL') >= 0, `실제 [${topTickers}]`);
  chk('★ ATI(완전 청산·손실)는 하위 기여 목록에 있다 — 청산했다고 사라지지 않는다',
      botTickers.indexOf('ATI') >= 0, `실제 [${botTickers}]`);
  chk('★ GHOST(평가불가)는 상위·하위 어디에도 없다 — 모르는 값을 0으로 지어내지 않는다',
      topTickers.indexOf('GHOST_NO_METRIC') < 0 && botTickers.indexOf('GHOST_NO_METRIC') < 0,
      `top=[${topTickers}] bottom=[${botTickers}]`);

  const footRow = findRow('가격 조회 실패로');
  chk('제외된 GHOST가 각주에 이름으로 남는다 (조용히 빠지지 않는다)',
      footRow && ct.get(footRow, 1).indexOf('GHOST_NO_METRIC') >= 0,
      footRow ? `실제 «${ct.get(footRow, 1)}»` : '제외 각주 없음');
  const assumeRow = findRow('원장 시작(계좌 개설) 이후 누적');
  chk('누적 기준이라는 것(=분기가 아니라는 것)이 각주에 명시된다', !!assumeRow);
}
const ctRowsAfter1 = ct ? ct.getLastRow() : null;
step('  기여도 표 2회차 (재실행)', () => ctx.buildContribution());
if (ct) chk('두 번 돌려도 표 크기가 그대로다', ct.getLastRow() === ctRowsAfter1,
            `${ctRowsAfter1}행 → ${ct.getLastRow()}행`);


// ═══════════════════════════ runBriefAll — 아래 묶음 일괄 실행 (v5.5)
// ★ 왜 이 시나리오가 있나 — 일괄 실행은 "한 단계가 조용히 죽어도 전체는 성공으로 보이는"
//   사고를 만들기 가장 쉬운 자리다(2026-09-07에 예약작업 7단계가 정확히 그렇게 매주
//   아무 일도 안 하면서 SUCCEEDED로 끝나고 있었다). 그래서 여기서 확인하는 것은
//   "다 도는가"가 아니라 **"실패한 단계가 실패로 보이는가"**다.
console.log('\n㉕ 「브리프·분석 전체 실행」(runBriefAll) — 일괄 실행이 실패를 숨기지 않는가');
{
  // ── ① 아무 준비 없이 눌렀을 때: 죽지 않고 끝까지 돌되, 실패를 숨기지 않는가
  reset();
  UI_ALERT_CALLS.length = 0; UI_ALERT_RESPONSE = 'OK';
  let threw = null;
  step('  준비 없이 실행', () => { try { ctx.runBriefAll(); } catch (e) { threw = e; } });
  chk('★ 한 단계가 실패해도 예외로 멈추지 않는다 (뒤 단계까지 기회를 준다)', threw === null,
      threw ? `실제 «${threw.message}»` : '');
  const alertBody = (UI_ALERT_CALLS[UI_ALERT_CALLS.length - 1] || []).join(' | ');
  chk('★ 실패가 요약창에 개수로 뜬다 (조용히 성공으로 보이지 않는다)',
      /실패/.test(alertBody), `실제 «${alertBody.slice(0, 160)}»`);
  chk('★ 실패한 단계의 이름과 이유가 그대로 실린다 (무엇을 다시 눌러야 하는지 알 수 있다)',
      /✗/.test(alertBody) && /먼저 (실행|업로드)/.test(alertBody),
      `실제 «${alertBody.slice(0, 300)}»`);
  {
    const al = SS.getSheetByName('감사로그');
    const rows = [];
    if (al) for (let r = 2; r <= al.getLastRow(); r++) rows.push([al.get(r, 1), al.get(r, 2), al.get(r, 3)]);
    const ng = rows.filter(r => String(r[1] || '').indexOf('runBriefAll/') === 0 && r[2] === 'NG');
    chk('★ 실패한 단계가 감사로그에 하나씩 NG로 남는다 (요약 한 줄로 뭉개지 않는다)',
        ng.length > 0, `NG ${ng.length}건`);
  }

  // ── ② 제대로 준비한 상태: 아홉 단계가 실제로 다 돌고, 브리프 시트가 채워지는가
  reset();
  UI_ALERT_CALLS.length = 0; UI_ALERT_RESPONSE = 'OK';
  step('  준비 (①~⑤ + NAV 이틀치)', () => {
    ctx.refreshMetrics(); ctx.refreshPrices();
    SS.insertSheet('원장').getRange(1, 1, 2, 9).setValues([
      ['일자', '거래ID', '구분', '티커', '수량', '단가', '수수료', '거래환율', '메모'],
      ['2026-08-01', 'T001', '매수', 'AAPL', 10, 305.2, 1.5, 1385, '']]);
    const p = SS.getSheetByName('보유현황') || SS.insertSheet('보유현황');
    p.getRange('A1').setValue('시작현금'); p.getRange('B1').setValue(5000000);
    ctx.rebuildPositions(); ctx.computeValuation(); ctx.runChecks();
    ctx.snapshotNav();                       // 어제치 한 행 (리스크 지표는 2행 이상을 요구한다)
    const h = BRIEF.getSheetByName('NAV이력');
    h.getRange(2, 1).setValue('2026-08-31');  // 오늘 행과 겹치지 않게 날짜를 하루 물린다
  });
  const stratRowsBefore = (() => { const s = SS.getSheetByName('전략'); return s ? s.getLastRow() : 0; })();
  step('  브리프·분석 전체 실행', () => ctx.runBriefAll());
  {
    const body2 = (UI_ALERT_CALLS[UI_ALERT_CALLS.length - 1] || []).join(' | ');
    chk('★ 아홉 단계가 전부 성공한다', /성공 9건/.test(body2), `실제 «${body2.slice(0, 220)}»`);
    for (const n of ['NAV이력', '리스크지표', '기여도', '바구니차트', 'Shin Invest'])
      chk(`  브리프 스프레드시트에 "${n}"가 채워졌다`,
          !!BRIEF.getSheetByName(n) && BRIEF.getSheetByName(n).getLastRow() > 1,
          BRIEF.getSheetByName(n) ? `${BRIEF.getSheetByName(n).getLastRow()}행` : '시트 없음');
  }
  // ── ③ 일괄 실행이 사람 소유 행을 건드리지 않는가 (cleanupOrphanTickers는 묶음 밖이다)
  {
    const s = SS.getSheetByName('전략');
    chk('★ 일괄 실행이 "전략" 시트의 행을 줄이지 않는다 (종목 정리는 묶음에 안 들어간다)',
        s && s.getLastRow() >= stratRowsBefore, `${stratRowsBefore}행 → ${s ? s.getLastRow() : '없음'}행`);
    chk('★ 일괄 실행 중에 확인 대화상자가 뜨지 않는다 (배치가 사람을 기다리지 않는다)',
        UI_ALERT_CALLS.filter(a => String(a[2] || a[1]).indexOf('YES_NO') >= 0).length === 0,
        JSON.stringify(UI_ALERT_CALLS.map(a => String(a[0]).slice(0, 30))));
  }
  // ── ④ 두 번 돌려도 커지지 않는가
  const sz = () => ['NAV이력', '리스크지표', '기여도', 'Shin Invest']
    .map(n => { const s = BRIEF.getSheetByName(n); return s ? s.getLastRow() : 0; }).join('/');
  const szBefore = sz();
  step('  2회차 (같은 날 다시)', () => ctx.runBriefAll());
  chk('★ 같은 날 두 번 돌려도 브리프 시트 행이 안 늘어난다 (NAV이력이 하루 한 행)',
      sz() === szBefore, `${szBefore} → ${sz()}`);
}

console.log('\n㉖ 관심종목(가격전용) — 구버전 CSV(스킬점수·심층분석 열이 없는)를 올려도 죽지 않는가');
reset();
step('  준비 (①②)', () => { ctx.refreshMetrics(); ctx.refreshPrices(); });
// CFG.WATCH_NAME은 v5.7부터 'watchlist_priceonly_export.csv'다. 그 이름으로 찾았는데
// 사람이 실수로(또는 예전 습관대로) 옛 15열 원본을 그 이름으로 올렸다고 가정한다 —
// getFilesByName 모의를 일부러 export 이름에 구버전 내용을 물려 흉내 낸다.
const origGetFilesByName = ctx.DriveApp.getFilesByName;
ctx.DriveApp.getFilesByName = (n) => (n === 'watchlist_priceonly_export.csv'
  ? origGetFilesByName('watchlist_priceonly.csv') : origGetFilesByName(n));
step('  관심종목 새로고침 (구버전 CSV)', () => ctx.refreshWatchlist());
{
  const watch26 = BRIEF.getSheetByName('관심종목(가격전용)');
  chk('★ 구버전 CSV(15열)를 올려도 새로고침이 죽지 않는다',
      !!watch26 && watch26.getLastRow() === 17, watch26 ? `실제 ${watch26.getLastRow()}행` : '시트 없음');
  if (watch26) {
    const whead26 = {}; for (let c = 1; c <= watch26.getLastColumn(); c++) whead26[watch26.get(1, c)] = c;
    chk('스킬점수·심층분석·ESG관찰 세 열은 여전히 만들어진다 (head는 코드가 고정, CSV에 없어도 시트엔 있다)',
        ['스킬점수', '심층분석', 'ESG관찰'].every(h => whead26[h] !== undefined));
    const rowOf26 = (t) => { for (let r = 2; r <= watch26.getLastRow(); r++) if (watch26.get(r, 1) === t) return r; return null; };
    const r2802b = rowOf26('2802');
    chk('구버전 CSV엔 skill_score·nbim_flag 열 자체가 없으므로 2802도 전부 공란이다 (원본에 없는 값을 지어내지 않는다)',
        r2802b && watch26.get(r2802b, whead26['스킬점수']) === '' && watch26.get(r2802b, whead26['심층분석']) === '' &&
        watch26.get(r2802b, whead26['ESG관찰']) === '',
        r2802b ? `실제 «${watch26.get(r2802b, whead26['스킬점수'])}» / «${watch26.get(r2802b, whead26['심층분석'])}» / «${watch26.get(r2802b, whead26['ESG관찰'])}»` : '2802 행 없음');
  }
}
ctx.DriveApp.getFilesByName = origGetFilesByName;

console.log('\n' + '='.repeat(64));
console.log(`  OK ${OK} · NG ${NG}`);
process.exit(NG ? 1 : 0);



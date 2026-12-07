/*
 리코스 앱 이용 기록 (Google Apps Script)
 ※ 사전 가입 검증에 쓴 시트가 아니라 "새 구글 시트"에 붙인다.

 설치
  1) 새 구글 시트 > 확장 프로그램 > Apps Script 에 이 파일 내용을 붙여 저장한다.
  2) 함수 목록에서 setup 을 한 번 실행한다 (usage, summary 탭이 만들어진다).
  3) 배포 > 새 배포 > 웹 앱. 실행: 나 / 액세스: 모든 사용자. 나온 /exec 주소를 앱 설정(APPS_SCRIPT_URL)에 넣는다.

 받는 값: 서버 시각, 무작위 사용자 번호, 접속 번호, 동작 이름, 코스 번호(무작위), 세부 값, 기기 종류.
 과목명, 복습 내용, 이름, 이메일, IP는 받지도 저장하지도 않는다.
 시트의 공개 범위: 제출 양식이 DB 주소를 공개하라고 하므로 "링크가 있는 모든 사용자 - 뷰어"로 둔다.
 이 시트에는 무작위 번호와 동작 이름만 있어서 개인 정보가 없다. 편집 권한은 주지 않는다.
*/
var EVENTS = ['visit', 'sample_start', 'add_open', 'material_added', 'report_open', 'report_preview', 'report_done', 'more_made', 'reschedule', 'practice_done', 'share', 'guide_open', 'guide_close'];
var HEADER = ['time', 'user', 'session', 'event', 'course', 'detail', 'device'];

// 시트 주소의 /d/ 와 /edit 사이의 긴 글자. 비워 두면 이 스크립트가 붙어 있는 시트를 쓴다.
// 스크립트를 시트의 확장 프로그램 메뉴가 아닌 곳에서 만들었으면 여기에 적는다.
var SHEET_ID = '';

function spreadsheet_() {
  return SHEET_ID ? SpreadsheetApp.openById(SHEET_ID) : SpreadsheetApp.getActive();
}

// usage 탭이 없으면 만든다 (setup을 실행하지 않았어도 기록이 쌓이게)
function usageSheet_(ss) {
  var sheet = ss.getSheetByName('usage') || ss.insertSheet('usage');
  if (sheet.getLastRow() === 0) sheet.appendRow(HEADER);
  return sheet;
}

// 시트에서 수식으로 실행되지 않게 하고, 길이를 제한한다
function clean_(value, max) {
  var text = String(value === undefined || value === null ? '' : value).slice(0, max);
  return /^[=+\-@\t\r]/.test(text) ? "'" + text : text;
}

function doPost(e) {
  var lock = LockService.getScriptLock();
  try {
    var raw = e && e.postData && e.postData.contents;
    if (!raw || raw.length > 2000) return json_({ ok: false });
    var body = JSON.parse(raw);
    if (!body || body.action !== 'event' || EVENTS.indexOf(body.event) < 0) return json_({ ok: false });
    if (!/^[A-Za-z0-9\-]{6,64}$/.test(String(body.uid || ''))) return json_({ ok: false });
    lock.waitLock(10000);
    usageSheet_(spreadsheet_()).appendRow([
      new Date(), clean_(body.uid, 64), clean_(body.session, 64), body.event,
      clean_(body.token, 64), clean_(body.detail, 200), clean_(body.device, 10)
    ]);
    return json_({ ok: true });
  } catch (err) {
    // 원인을 알 수 있게 짧은 오류 설명을 돌려준다 (내부 주소나 값은 담지 않는다)
    return json_({ ok: false, error: String(err).slice(0, 120) });
  } finally {
    lock.releaseLock();
  }
}

function json_(value) {
  return ContentService.createTextOutput(JSON.stringify(value)).setMimeType(ContentService.MimeType.JSON);
}

// 해당 동작을 한 사람 수. 시험용 기기(번호가 test- 로 시작)는 뺀다.
// 한 명도 없으면 0 (COUNTUNIQUE는 빈 결과를 1로 세므로 쓰지 않는다)
function usersWith_(event) {
  return '=IFERROR(ROWS(UNIQUE(FILTER(usage!B2:B, usage!D2:D="' + event + '", LEFT(usage!B2:B, 5)<>"test-"))), 0)';
}

function setup() {
  var ss = spreadsheet_();
  usageSheet_(ss);

  var summary = ss.getSheetByName('summary') || ss.insertSheet('summary');
  var rows = [
    ['항목', '값'],
    ['앱을 연 사람', usersWith_('visit')],
    ['자료를 등록한 사람', usersWith_('material_added')],
    ['복습을 한 번이라도 끝낸 사람 (샘플 제외)', usersWith_('report_done')],
    ['자료를 등록한 사람 중 첫 복습을 끝낸 비율', '=IF(B3=0, "", B4/B3)'],
    ['일정을 다시 짠 사람', usersWith_('reschedule')],
    ['주의', '사람 수는 브라우저마다 만든 무작위 번호 기준이다. 같은 사람이 기기나 브라우저를 바꾸면 따로 센다. 앱에서 시험용 기기로 표시한 기록은 뺀다. 표시하기 전의 기록은 직접 빼야 한다.']
  ];
  summary.getRange(1, 1, rows.length, 2).setValues(rows);
  summary.getRange('B5').setNumberFormat('0.0%');
  summary.setColumnWidth(1, 300);
  summary.setColumnWidth(2, 420);
}

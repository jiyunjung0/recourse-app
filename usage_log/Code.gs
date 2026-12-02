/*
 리코스 앱 이용 기록 (Google Apps Script)
 ※ 사전 가입 검증에 쓴 시트가 아니라 "새 구글 시트"에 붙인다.

 설치
  1) 새 구글 시트 > 확장 프로그램 > Apps Script 에 이 파일 내용을 붙여 저장한다.
  2) 함수 목록에서 setup 을 한 번 실행한다 (usage, summary 탭이 만들어진다).
  3) 배포 > 새 배포 > 웹 앱. 실행: 나 / 액세스: 모든 사용자. 나온 /exec 주소를 앱 설정(APPS_SCRIPT_URL)에 넣는다.

 받는 값: 서버 시각, 무작위 사용자 번호, 접속 번호, 동작 이름, 코스 번호(무작위), 세부 값, 기기 종류.
 과목명, 복습 내용, 이름, 이메일, IP는 받지도 저장하지도 않는다.
 시트의 공개 범위는 "제한됨"으로 둔다.
*/
var EVENTS = ['visit', 'material_added', 'report_open', 'report_preview', 'report_done', 'reschedule', 'practice_done', 'share'];
var HEADER = ['time', 'user', 'session', 'event', 'course', 'detail', 'device'];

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
    SpreadsheetApp.getActive().getSheetByName('usage').appendRow([
      new Date(), clean_(body.uid, 64), clean_(body.session, 64), body.event,
      clean_(body.token, 64), clean_(body.detail, 200), clean_(body.device, 10)
    ]);
    return json_({ ok: true });
  } catch (err) {
    return json_({ ok: false });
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
  var ss = SpreadsheetApp.getActive();
  var usage = ss.getSheetByName('usage') || ss.insertSheet('usage');
  if (usage.getLastRow() === 0) usage.appendRow(HEADER);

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

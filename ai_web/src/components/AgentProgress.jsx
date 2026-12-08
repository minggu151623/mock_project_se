// Tiến trình trực tiếp của Agent: bước nào đang chạy, bước nào xong hay lỗi, Agent xử lý lỗi thế nào.
// Chỉ hiện những gì runtime đã ghi vào trace (tool, kết quả, thời gian, lý do phục hồi). Không có chain-of-thought.
// Mỗi bước có nhãn ai làm: Gemini (bước có gọi model) hay Code (chỉ chạy code/rule, không cần LLM).
import { useCallback, useEffect, useState } from 'react';

const ACTIONS = {
  RETRY: 'Thử lại bước này',
  SKIP: 'Bỏ qua bước, đi tiếp',
  ASK_USER: 'Dừng, hỏi lại người dùng',
  STOP: 'Dừng, chuyển xử lý thủ công',
};
const DECIDED_BY = {
  LLM: { text: m => `${m} quyết định`, cls: 'ap-by-llm' },
  RULE: { text: () => 'Luật cố định', cls: 'ap-by-code' },
  FALLBACK: { text: m => `${m} lỗi → luật dự phòng`, cls: 'ap-by-warn' },
};
const END = {
  NEED_USER: 'Đã chuẩn bị xong, chờ người dùng xem lại',
  DONE: 'Đã chạy xong',
  FAILED: 'Đã dừng',
  LIMIT_REACHED: 'Đạt giới hạn số bước',
  DISABLED: 'Tính năng đã bị tắt',
};

// Gom sự kiện thành các dòng theo thứ tự: mỗi bước một dòng, mỗi lần phục hồi một dòng ngay dưới bước lỗi.
function modelName(provider) {
  if (provider === 'gemini') return 'Gemini';
  if (provider === 'fake') return 'Model giả lập';
  return provider || 'Model';
}

function toRows(events) {
  const rows = [];
  const find = (kind, seq) => {
    for (let i = rows.length - 1; i >= 0; i--) {
      if (rows[i].kind === kind && rows[i].seq === seq && rows[i].running) return rows[i];
    }
    return null;
  };
  for (const e of events) {
    if (e.type === 'step_start') rows.push({ kind: 'step', seq: e.seq, tool: e.tool, label: e.label, running: true, at: e.at });
    else if (e.type === 'step_end') Object.assign(find('step', e.seq) || {}, { running: false, ...pick(e) });
    else if (e.type === 'recovery_start') rows.push({ kind: 'recovery', seq: e.seq, tool: e.tool, running: true, at: e.at });
    else if (e.type === 'recovery') {
      const row = find('recovery', e.seq);
      if (row) Object.assign(row, { running: false, ...pick(e) });
      else rows.push({ kind: 'recovery', seq: e.seq, tool: e.tool, running: false, ...pick(e) });
    } else if (e.type === 'llm_start' && e.purpose === 'decision') {
      // Model đang được hỏi nên chạy bước nào tiếp theo.
      rows.push({ kind: 'decision', seq: e.seq, running: true, calling: true, provider: e.provider, at: e.at });
    } else if (e.type === 'llm_start' || e.type === 'llm_end') {
      // Lời gọi model đang diễn ra trong bước (hoặc trong lúc chọn cách phục hồi / chọn bước).
      const kind = { recovery: 'recovery', decision: 'decision' }[e.purpose] || 'step';
      const row = find(kind, e.seq);
      if (row) Object.assign(row, { calling: e.type === 'llm_start', provider: e.provider || row.provider });
    } else if (e.type === 'decision') {
      const row = find('decision', e.seq);
      const info = { running: false, calling: false, choice: e };
      if (row) Object.assign(row, info);
      else if (e.kind !== 'SINGLE') rows.push({ kind: 'decision', seq: e.seq, ...info }); // bước duy nhất: không cần dòng riêng
    }
  }
  return rows;
}

function pick({ outcome, duration_ms, attempt, message, action, decided_by, reason, llm }) {
  return { outcome, duration_ms, attempt, message, action, decided_by, reason, llm, calling: false };
}

// Nhãn ai làm bước này. Đang chạy: chỉ biết khi model đang được gọi. Xong: theo số lần gọi runtime đếm được.
function WhoTag({ row }) {
  if (row.running) {
    return row.calling ? <span className="chip ap-by-llm ap-live">Đang gọi {modelName(row.provider)}…</span> : null;
  }
  const llm = row.llm;
  if (!llm) return null; // bước bị từ chối trước khi chạy
  if (llm.calls === 0) return <span className="chip ap-by-code" title="Bước này chỉ chạy code/rule, không gọi LLM">Code</span>;
  const name = modelName(llm.provider);
  if (llm.failed === 0) {
    return <span className="chip ap-by-llm" title={llm.model || ''}>{name}{llm.calls > 1 ? ` · ${llm.calls} lần` : ''}</span>;
  }
  const why = llm.reasons?.join(', ');
  return (
    <span className="chip ap-by-warn" title={why ? `Lỗi: ${why}` : ''}>
      {llm.ok > 0 ? `${name} · ${llm.failed}/${llm.calls} lần lỗi` : `${name} lỗi → dùng rule`}
    </span>
  );
}

function seconds(ms) {
  return `${(ms / 1000).toLocaleString('vi-VN', { minimumFractionDigits: 1, maximumFractionDigits: 1 })} giây`;
}

function useNow(active) {
  const [now, setNow] = useState(() => performance.now());
  useEffect(() => {
    if (!active) return undefined;
    const id = setInterval(() => setNow(performance.now()), 200);
    return () => clearInterval(id);
  }, [active]);
  return now;
}

function Icon({ row }) {
  if (row.running) return <span className="ap-icon ap-spin" aria-label="Đang chạy" />;
  if (row.kind === 'recovery') return <span className="ap-icon ap-rec" aria-hidden="true">↳</span>;
  if (row.outcome === 'OK') return <span className="ap-icon ap-ok" aria-label="Xong">✓</span>;
  return <span className="ap-icon ap-err" aria-label="Lỗi">✕</span>;
}

function stepName(tool) {
  return tool === 'FINISH' ? 'kết thúc' : tool;
}

// Dòng "ai chọn bước tiếp theo": model chọn giữa các bước hợp lệ, code chặn đề xuất sai, hoặc luật bắt dừng.
function DecisionRow({ row, provider }) {
  const name = modelName(row.provider || provider);
  if (row.running) {
    return (
      <li className="ap-row ap-sub ap-decision">
        <span className="ap-icon ap-spin" aria-label="Đang chọn" />
        <div className="ap-main"><span>Đang hỏi {name} nên chạy bước nào tiếp theo…</span></div>
      </li>
    );
  }
  const d = row.choice;
  const others = d.options.filter(o => o !== d.chosen);
  let text;
  let tag;
  if (d.kind === 'FORCED') {
    text = 'Dừng theo luật';
    tag = <span className="chip ap-by-code">Luật cố định</span>;
  } else if (d.decided_by === 'LLM') {
    text = <>Chạy <span className="code">{stepName(d.chosen)}</span> trước{others.length ? <> (thay vì <span className="code">{others.map(stepName).join(', ')}</span>)</> : null}</>;
    tag = <span className="chip ap-by-llm">{name} chọn</span>;
  } else if (d.decided_by === 'FALLBACK') {
    text = <>Chạy <span className="code">{stepName(d.chosen)}</span> (bước mặc định)</>;
    tag = <span className="chip ap-by-warn">{d.proposal ? `${name} đề xuất sai → code chặn` : `${name} lỗi → mặc định`}</span>;
  } else {
    text = <>Chạy <span className="code">{stepName(d.chosen)}</span> theo thứ tự mặc định</>;
    tag = <span className="chip ap-by-code">Code</span>;
  }
  return (
    <li className="ap-row ap-sub ap-decision">
      <span className="ap-icon ap-dec" aria-hidden="true">◆</span>
      <div className="ap-main">
        <span className="ap-label">{text}</span>
        {tag}
        <div className="ap-detail">
          {d.kind === 'CHOICE' && <>Bước hợp lệ lúc này: {d.options.map(stepName).join(', ')}. </>}
          {d.reason}
        </div>
      </div>
    </li>
  );
}

function Row({ row, now, provider }) {
  if (row.kind === 'decision') return <DecisionRow row={row} provider={provider} />;
  if (row.kind === 'recovery') {
    return (
      <li className="ap-row ap-sub">
        <Icon row={row} />
        <div className="ap-main">
          {row.running ? (
            <span>{row.calling ? `Đang hỏi ${modelName(row.provider)} nên xử lý lỗi thế nào…` : 'Đang chọn cách xử lý lỗi…'}</span>
          ) : (
            <>
              <span className="ap-label">{ACTIONS[row.action] || row.action}</span>
              {DECIDED_BY[row.decided_by] ? (
                <span className={`chip ${DECIDED_BY[row.decided_by].cls}`}>
                  {DECIDED_BY[row.decided_by].text(modelName(row.provider || provider))}
                </span>
              ) : <span className="chip">{row.decided_by}</span>}
              {row.reason && <div className="ap-detail">{row.reason}</div>}
            </>
          )}
        </div>
      </li>
    );
  }
  return (
    <li className={`ap-row${row.running ? ' ap-running' : ''}`}>
      <Icon row={row} />
      <div className="ap-main">
        <span className="ap-label">{row.label}</span>
        <span className="code ap-tool">{row.tool}</span>
        <WhoTag row={row} />
        {!row.running && row.outcome !== 'OK' && (
          <div className="ap-detail ap-detail-err">{row.outcome}{row.message ? `: ${row.message}` : ''}</div>
        )}
      </div>
      <span className="ap-time">
        {row.running ? seconds(now - row.at) : `${row.duration_ms} ms${row.attempt > 1 ? ` · lần ${row.attempt}` : ''}`}
      </span>
    </li>
  );
}

// Giữ danh sách sự kiện cho một lần chạy: `reset()` trước khi chạy, truyền `onEvent` cho hàm stream của api.js.
export function useAgentEvents() {
  const [events, setEvents] = useState([]);
  const onEvent = useCallback(ev => setEvents(list => [...list, { ...ev, at: performance.now() }]), []);
  const reset = useCallback(() => setEvents([]), []);
  return { events, onEvent, reset };
}

export default function AgentProgress({ events, running }) {
  const now = useNow(running);
  const [open, setOpen] = useState(true);
  const start = events.find(e => e.type === 'start');
  const end = events.find(e => e.type === 'end');
  const rows = toRows(events);
  const steps = rows.filter(r => r.kind === 'step');
  const chosenByModel = events.filter(e => e.type === 'decision' && e.decided_by === 'LLM').length;
  const hadTrouble = rows.some(r => r.kind === 'recovery' || (!r.running && r.outcome && r.outcome !== 'OK'));
  const last = events[events.length - 1];
  const elapsed = start ? (end ? end.at : last && !running ? last.at : now) - start.at : 0;
  const done = steps.filter(r => r.llm);
  const byModel = done.filter(r => r.llm.calls > 0);
  const provider = byModel.find(r => r.llm.provider)?.llm.provider || rows.find(r => r.provider)?.provider;

  // Chạy xong mà không lỗi thì thu gọn, như Claude Code; có lỗi hay phục hồi thì để mở cho người dùng xem.
  useEffect(() => {
    if (running) setOpen(true);
    else if (end && !hadTrouble) setOpen(false);
  }, [running, end, hadTrouble]);

  if (!running && events.length === 0) return null;
  const title = running
    ? (steps.length ? `Agent đang chạy bước ${steps.length}` : 'Agent đang khởi động…')
    : end ? `${END[end.status] || end.status} · ${end.steps_used} bước` : 'Agent đã dừng';

  return (
    <details className="card agent-progress" open={open} onToggle={e => setOpen(e.currentTarget.open)}>
      <summary className="ap-head">
        {running ? <span className="ap-icon ap-spin" aria-hidden="true" /> : <span className={`ap-icon ${end?.status === 'FAILED' ? 'ap-err' : 'ap-ok'}`} aria-hidden="true">{end?.status === 'FAILED' ? '✕' : '✓'}</span>}
        <strong role="status" aria-live="polite">{title}</strong>
        {start && <span className="muted small">{seconds(elapsed)}</span>}
        {done.length > 0 && (
          <span className="small muted">· {modelName(provider)} làm {byModel.length}/{done.length} bước</span>
        )}
        {chosenByModel > 0 && (
          <span className="small muted">· {modelName(provider)} chọn thứ tự {chosenByModel} lần</span>
        )}
        {start && <span className="code muted small ap-trace">{start.trace_code}</span>}
      </summary>
      {start?.steps_done > 0 && (
        <p className="ap-resume small muted">Chạy tiếp từ tiến độ đã lưu: {start.steps_done} bước đã xong ở lần trước.</p>
      )}
      {start?.order_by === 'LLM' && (
        <p className="ap-legend small muted">
          Code tính các bước hợp lệ; khi có nhiều bước hợp lệ, <span className="chip ap-by-llm">{modelName(provider)} chọn</span> bước chạy trước.
          Đề xuất sai thì code chặn và chạy bước mặc định. Trong từng bước:
          {' '}<span className="chip ap-by-llm">{modelName(provider)}</span> có gọi model
          {' '}<span className="chip ap-by-code">Code</span> chỉ chạy code/rule.
        </p>
      )}
      {start?.order_by === 'CODE' && (
        <p className="ap-legend small muted">
          Thứ tự các bước do code quyết định, không hỏi LLM.
          {' '}<span className="chip ap-by-llm">{modelName(provider)}</span> bước có gọi model
          {' '}<span className="chip ap-by-code">Code</span> bước chỉ chạy code/rule.
        </p>
      )}
      <ol className="ap-list">
        {rows.map((row, i) => <Row key={`${row.kind}-${row.seq}-${i}`} row={row} now={now} provider={provider} />)}
      </ol>
      {end?.status === 'FAILED' && end.stop_reason && <p className="ap-stop">{end.stop_reason}</p>}
    </details>
  );
}

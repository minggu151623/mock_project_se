import { useState } from 'react';
import { ai } from '../api.js';
import FallbackNotice from '../components/FallbackNotice.jsx';
import PendingActionCard from '../components/PendingActionCard.jsx';
import ReviewPanel from '../components/ReviewPanel.jsx';

const SERVICE_NAMES = { TRANSPORT: 'Vận tải', RENTAL: 'Thuê xe', WAREHOUSE: 'Kho trung chuyển', UNKNOWN: 'Chưa xác định' };
const INTENT_NAMES = { INFORMATION: 'Hỏi thông tin', QUOTE: 'Yêu cầu báo giá', CHANGE: 'Thay đổi yêu cầu', COMPLAINT: 'Khiếu nại', OTHER: 'Khác / cần xem lại' };
const PRIORITY_NAMES = { URGENT: 'Khẩn cấp', HIGH: 'Cao', NORMAL: 'Bình thường' };
const CONTACT_NAMES = { contact_name: 'Người liên hệ', phone: 'Số điện thoại', email: 'Email' };
const FIELD_NAMES = {
  service_type: 'Loại dịch vụ',
  pickup_address: 'Điểm lấy hàng', delivery_address: 'Điểm giao hàng', cargo_description: 'Loại hàng',
  cargo_weight_kg: 'Khối lượng (kg)', planned_pickup_at: 'Thời gian lấy hàng', committed_end: 'Hạn giao cam kết',
  pickup_from_warehouse: 'Lấy từ kho', vehicle_type: 'Loại xe', min_capacity_kg: 'Tải trọng tối thiểu (kg)',
  requested_start: 'Bắt đầu thuê', requested_end: 'Kết thúc thuê', purpose: 'Mục đích thuê',
  expected_in_at: 'Dự kiến nhập kho', expected_out_at: 'Dự kiến xuất kho', lines: 'Mặt hàng',
};
const RESULT_LABELS = { handoff_summary: 'Tóm tắt bàn giao', unclear_points: 'Điểm chưa rõ' };

function show(value) {
  return typeof value === 'string' ? value : JSON.stringify(value, null, 2);
}

export default function CustomerIntake() {
  const [message, setMessage] = useState('');
  const [contact, setContact] = useState({ name: '', contact_name: '', phone: '', email: '' });
  const [requestCode, setRequestCode] = useState('');
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [fieldDraft, setFieldDraft] = useState({});
  const [normalizedDraft, setNormalizedDraft] = useState('');
  const [serviceDraft, setServiceDraft] = useState('');
  const [intentDraft, setIntentDraft] = useState('');
  const [editingFields, setEditingFields] = useState(false);
  const [savingFields, setSavingFields] = useState(false);

  const analyze = async event => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setData(null);
    try {
      const result = await ai.analyzeIntake({
        message: message.trim(), contact,
        ...(requestCode.trim() ? { request_code: requestCode.trim().toUpperCase() } : {}),
      });
      setData(result);
      setContact(result.result.output.contact || contact);
      setNormalizedDraft(result.result.output.normalized_text);
      setServiceDraft(result.result.output.service_type);
      setIntentDraft(result.result.output.intent);
      setFieldDraft(Object.fromEntries(Object.entries(result.result.output.extracted_fields)
        .map(([name, field]) => [name, typeof field.value === 'string' ? field.value : JSON.stringify(field.value, null, 2)])));
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  const output = data?.result?.output;

  const saveFieldCorrections = async () => {
    setSavingFields(true);
    setError(null);
    try {
      const corrections = {};
      if (normalizedDraft.trim() !== output.normalized_text) corrections.normalized_text = normalizedDraft.trim();
      if (serviceDraft !== output.service_type) corrections.service_type = serviceDraft;
      if (intentDraft !== output.intent) corrections.intent = intentDraft;
      if (Object.keys(contact).some(name => contact[name] !== (output.contact || {})[name])) {
        corrections.contact = contact;
      }
      const extractedCorrections = {};
      for (const [name, field] of Object.entries(output.extracted_fields)) {
        let value;
        if (typeof field.value === 'string') value = fieldDraft[name];
        else value = JSON.parse(fieldDraft[name]);
        if (JSON.stringify(value) !== JSON.stringify(field.value)) extractedCorrections[name] = value;
      }
      if (Object.keys(extractedCorrections).length) corrections.extracted_fields = extractedCorrections;
      if (Object.keys(corrections).length === 0) {
        setEditingFields(false);
        return;
      }
      const reviewBody = {
        result_code: data.result.code,
        result_version: data.result.result_version,
        corrections,
      };
      const updated = data.pending_action?.method === 'POST' && data.pending_action.status === 'PENDING'
        ? await ai.correctIntakeFields(data.pending_action.code, reviewBody)
        : await ai.reviewIntakeResult(data.result.code, reviewBody);
      setData({ ...data, result: updated.result, pending_action: updated.pending_action });
      setContact(updated.result.output.contact || contact);
      setFieldDraft(Object.fromEntries(Object.entries(updated.result.output.extracted_fields)
        .map(([name, field]) => [name, typeof field.value === 'string' ? field.value : JSON.stringify(field.value, null, 2)])));
      setEditingFields(false);
    } catch (err) {
      setError(err);
    } finally {
      setSavingFields(false);
    }
  };
  return (
    <div>
      <div>
        <h1>Tiếp nhận yêu cầu khách hàng</h1>
        <p className="muted">AI chuẩn hóa và đề xuất thông tin. SAL kiểm tra trước mọi thao tác ghi vào hệ thống.</p>
      </div>
      <form className="card" onSubmit={analyze}>
        <label>Nội dung khách gửi
          <textarea rows={6} required maxLength={5000} value={message}
                    onChange={event => setMessage(event.target.value)}
                    placeholder="Dán nội dung từ website, điện thoại hoặc email…" />
        </label>
        <div className="grid">
          <label>Tên khách hàng<input value={contact.name} onChange={event => setContact({ ...contact, name: event.target.value })} /></label>
          <label>Người liên hệ<input value={contact.contact_name} onChange={event => setContact({ ...contact, contact_name: event.target.value })} /></label>
          <label>Số điện thoại<input value={contact.phone} onChange={event => setContact({ ...contact, phone: event.target.value })} /></label>
          <label>Email (nếu có)<input type="email" value={contact.email} onChange={event => setContact({ ...contact, email: event.target.value })} /></label>
        </div>
        <label>Mã yêu cầu đã có (để ghi đề xuất làm rõ)
          <input value={requestCode} pattern="[Rr][Ee][Qq]-\d{6}" placeholder="Để trống nếu đang tiếp nhận mới"
                 onChange={event => setRequestCode(event.target.value)} />
        </label>
        <div><button className="btn primary" disabled={busy || !message.trim()}>{busy ? 'Đang phân tích…' : 'Phân tích yêu cầu'}</button></div>
      </form>
      <FallbackNotice error={error} />

      {output && (
        <>
          {data.request && <p className="muted">Hồ sơ {data.request.code} · trạng thái {data.request.status} · phiên bản {data.request.version}</p>}
          <section className="card">
            <h3>Chuẩn hóa nội dung</h3>
            <div className="diff">
              <div className="diff-side"><div className="diff-title">Nội dung gốc</div><pre>{data.original_text}</pre></div>
              <div className="diff-side"><div className="diff-title">Bản đề xuất</div>{editingFields ? <textarea rows={6} value={normalizedDraft} onChange={event => setNormalizedDraft(event.target.value)} /> : <pre>{output.normalized_text}</pre>}</div>
            </div>
            {output.normalization_reviewed_by_sal && <p className="muted">Bản chuẩn hóa đã được SAL chỉnh sửa và lưu thành phiên bản review mới.</p>}
            {output.normalization_changes.length > 0 ? (
              <ul>{output.normalization_changes.map((change, index) => <li key={index}>{change.before} → {change.after} <span className="muted">({change.reason})</span></li>)}</ul>
            ) : <p className="muted">Không đề xuất thay đổi nội dung.</p>}
          </section>

          <section className="card">
            <h3>Phân loại và ưu tiên</h3>
            {output.service_type === 'UNKNOWN' && <p role="alert">Cần hỏi khách chọn loại dịch vụ trước khi tạo yêu cầu: vận tải, thuê xe hay kho trung chuyển.</p>}
            <p>Dịch vụ: {editingFields ? <select value={serviceDraft} onChange={event => setServiceDraft(event.target.value)}>{Object.entries(SERVICE_NAMES).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select> : <strong>{SERVICE_NAMES[output.service_type]}</strong>} · độ tin cậy {(output.service_type_confidence * 100).toFixed(0)}%</p>
            <p>Ý định: {editingFields ? <select value={intentDraft} onChange={event => setIntentDraft(event.target.value)}>{Object.entries(INTENT_NAMES).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select> : <strong>{INTENT_NAMES[output.intent]}</strong>} · độ tin cậy {(output.intent_confidence * 100).toFixed(0)}%</p>
            <p>Ưu tiên: <strong>{PRIORITY_NAMES[output.priority.level]}</strong></p>
            {output.priority.reasons.length > 0 && <p className="muted">Căn cứ: {output.priority.reasons.join(', ')}</p>}
          </section>

          <section className="card">
            <h3>Gợi ý thông tin liên hệ</h3>
            {Object.keys(output.contact_evidence || {}).length ? <ul>{Object.entries(output.contact_evidence).map(([key, item]) => <li key={key}><strong>{CONTACT_NAMES[key] || key}:</strong> {item.value} <span className="muted">(nguồn: “{item.source_text}”)</span> <button type="button" className="btn ghost" onClick={() => { setContact({ ...contact, [key]: item.value }); setEditingFields(true); }}>Dùng gợi ý</button></li>)}</ul> : <p className="muted">Không tìm thấy số điện thoại/email/người liên hệ trong nội dung.</p>}
            <p className="muted">SAL xác nhận gợi ý rồi lưu bản review; nếu chưa có đề xuất tạo yêu cầu, hãy phân tích lại để dùng thông tin liên hệ đã xác nhận.</p>
          </section>

          <section className="card">
            <h3>Thông tin trích xuất</h3>
            {Object.keys(output.extracted_fields).length === 0 ? <p className="muted">Chưa trích xuất được trường nghiệp vụ.</p> : (
              <div className="table-wrap"><table className="table"><thead><tr><th>Trường</th><th>Giá trị đề xuất</th><th>Nguồn</th><th>Độ tin cậy</th><th>Trạng thái</th></tr></thead>
                <tbody>{Object.entries(output.extracted_fields).map(([name, field]) => (
                  <tr key={name}><td>{FIELD_NAMES[name] || name}</td><td>{editingFields ? <textarea rows={2} value={fieldDraft[name] ?? ""} onChange={event => setFieldDraft({ ...fieldDraft, [name]: event.target.value })} /> : <pre className="pre">{show(field.value)}</pre>}</td><td>{field.source_text}</td><td>{(field.confidence * 100).toFixed(0)}%</td><td>{field.status === 'CONFIRMED' ? 'Đã xác nhận' : field.status === 'CORRECTED' ? 'Đã đính chính' : 'AI trích xuất'}</td></tr>
                ))}</tbody></table></div>
            )}
            {(
              <div className="actions">
                {editingFields ? <>
                  <button type="button" className="btn ghost" disabled={savingFields} onClick={() => setEditingFields(false)}>Hủy sửa</button>
                  <button type="button" className="btn primary" disabled={savingFields} onClick={saveFieldCorrections}>{savingFields ? 'Đang lưu…' : 'Lưu bản review của SAL'}</button>
                </> : <button type="button" className="btn ghost" onClick={() => setEditingFields(true)}>Sửa chuẩn hóa, nhãn, trường và liên hệ</button>}
              </div>
            )}            <p>Trường bắt buộc còn thiếu hoặc chưa đủ tin cậy: {output.missing_fields.length ? output.missing_fields.map(name => FIELD_NAMES[name] || name).join(', ') : 'không có'}</p>
          </section>

          <section className="card">
            <h3>Làm rõ và bàn giao</h3>
            {Object.keys(output.clarification_questions).length > 0 && <ul>{Object.entries(output.clarification_questions).map(([field, question]) => <li key={field}><strong>{FIELD_NAMES[field] || field}:</strong> {question}</li>)}</ul>}
            {output.unclear_points.length > 0 && <ul>{output.unclear_points.map((point, index) => <li key={index}>{point}</li>)}</ul>}
            <p className="pre">{output.handoff_summary}</p>
          </section>

          <ReviewPanel result={data.result} labels={RESULT_LABELS}
                       editable={['handoff_summary', 'unclear_points']}
                       onUpdated={result => setData({ ...data, result })} />
          {data.pending_action && <PendingActionCard action={data.pending_action} />}
        </>
      )}
    </div>
  );
}

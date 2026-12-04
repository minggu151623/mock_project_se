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
  handover_location: 'Nơi bàn giao xe',
  expected_in_at: 'Dự kiến nhập kho', expected_out_at: 'Dự kiến xuất kho', lines: 'Mặt hàng',
  transport_required: 'Nhu cầu liên kết vận tải',
};
const RESULT_LABELS = { handoff_summary: 'Tóm tắt bàn giao', unclear_points: 'Điểm chưa rõ' };
const DUPLICATE_REASONS = {
  SAME_PHONE: 'trùng số điện thoại',
  SAME_EMAIL: 'trùng email',
  SAME_CUSTOMER: 'trùng mã khách hàng',
  CONTENT_SIMILARITY: 'nội dung/field dịch vụ tương đồng',
};

function show(value) {
  return typeof value === 'string' ? value : JSON.stringify(value, null, 2);
}

export default function CustomerIntake() {
  const [message, setMessage] = useState('');
  const [contact, setContact] = useState({ name: '', contact_name: '', phone: '', email: '' });
  const [analyzedContact, setAnalyzedContact] = useState({ name: '', contact_name: '', phone: '', email: '' });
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
  const [copyStatus, setCopyStatus] = useState('');

  const analyze = async event => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setData(null);
    try {
      const submittedContact = { ...contact };
      const result = await ai.analyzeIntake({
        message: message.trim(), contact: submittedContact,
        ...(requestCode.trim() ? { request_code: requestCode.trim().toUpperCase() } : {}),
      });
      setData(result);
      setAnalyzedContact(submittedContact);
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

  const copyHandoff = async () => {
    setCopyStatus('');
    try {
      if (!navigator.clipboard?.writeText) throw new Error('Clipboard không khả dụng trong trình duyệt này.');
      await navigator.clipboard.writeText(output.handoff_summary);
      setCopyStatus('Đã sao chép bản bàn giao.');
    } catch (err) {
      setError(err);
    }
  };

  const persistReview = async corrections => {
    setSavingFields(true);
    setError(null);
    setCopyStatus('');
    try {
      const reviewBody = {
        result_code: data.result.code,
        result_version: data.result.result_version,
        corrections,
      };
      const action = data.pending_action;
      const updated = action?.status === 'PENDING'
        ? await ai.reviewIntakeAction(action.code, reviewBody)
        : await ai.reviewIntakeResult(data.result.code, reviewBody);
      const output = { ...updated.result.output };
      for (const name of ['normalized_text', 'service_type', 'intent', 'handoff_summary', 'unclear_points']) {
        if (!(name in corrections)) output[name] = data.result.output[name];
      }
      if (!('service_type' in corrections) && !('extracted_fields' in corrections)) {
        output.extracted_fields = data.result.output.extracted_fields;
      } else if (!('service_type' in corrections)) {
        output.extracted_fields = { ...data.result.output.extracted_fields, ...output.extracted_fields };
      }
      const reviewedResult = { ...updated.result, output };
      setData({ ...data, result: reviewedResult, pending_action: updated.pending_action });
      setAnalyzedContact({ ...contact });
      setFieldDraft(Object.fromEntries(Object.entries(reviewedResult.output.extracted_fields)
        .map(([name, field]) => [name, typeof field.value === 'string' ? field.value : JSON.stringify(field.value, null, 2)])));
      setNormalizedDraft(reviewedResult.output.normalized_text);
      setServiceDraft(reviewedResult.output.service_type);
      setIntentDraft(reviewedResult.output.intent);
      setEditingFields(false);
      return updated;
    } catch (err) {
      setError(err);
      throw err;
    } finally {
      setSavingFields(false);
    }
  };

  const saveFieldCorrections = async () => {
    try {
      const corrections = {};
      if (normalizedDraft.trim() !== output.normalized_text) corrections.normalized_text = normalizedDraft.trim();
      if (serviceDraft !== output.service_type) corrections.service_type = serviceDraft;
      if (intentDraft !== output.intent) corrections.intent = intentDraft;
      const contactChanged = Object.keys(contact).some(name => contact[name] !== analyzedContact[name]);
      const pendingCreate = data.pending_action?.status === 'PENDING' && data.pending_action.method === 'POST';
      if (contactChanged && pendingCreate) {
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
        if (contactChanged) setAnalyzedContact({ ...contact });
        setEditingFields(false);
        return;
      }
      await persistReview(corrections);
    } catch (err) {
      setError(err);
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
          {data.request && <>
            <p className="muted">Hồ sơ {data.request.code} · trạng thái {data.request.status} · phiên bản {data.request.version}</p>
            <p role="note">Đang làm rõ hồ sơ hiện hữu. Nhãn và field SAL sửa chỉ được lưu trong snapshot AI; core hiện chỉ nhận phần clarification, chưa hỗ trợ cập nhật service_type/service_data.</p>
          </>}
          {data.similar_requests && (
            <section className="card" aria-live="polite">
              <h3>Kiểm tra yêu cầu có thể trùng</h3>
              <p className="muted">Đây là gợi ý để SAL tự đối chiếu, không phải kết luận trùng và không tự gộp hồ sơ.</p>
              {data.similar_requests.matches.length ? (
                <ul>{data.similar_requests.matches.map(candidate => (
                  <li key={candidate.code}>
                    <strong>{candidate.code}</strong> · {SERVICE_NAMES[candidate.service_type] || candidate.service_type} · {candidate.status}
                    <br />Căn cứ: {candidate.reasons.map(reason => DUPLICATE_REASONS[reason] || reason).join(', ')}
                    {candidate.matched_fields?.length > 0 && <span> · Trường nội dung khớp: {candidate.matched_fields.map(name => FIELD_NAMES[name] || name).join(', ')}</span>}
                  </li>
                ))}</ul>
              ) : <p>Không tìm thấy ứng viên theo các quy tắc hiện tại.</p>}
              <p className="muted">Đã kiểm tra {data.similar_requests.checked} yêu cầu đang mở.
                {data.similar_requests.truncated && ' Có giới hạn quét; danh sách chưa bao phủ toàn bộ yêu cầu.'}
              </p>
            </section>
          )}
          <section className="card">
            <h3>Chuẩn hóa nội dung</h3>
            <div className="diff">
              <div className="diff-side"><div className="diff-title">Nội dung gốc</div><pre>{data.original_text}</pre></div>
              <div className="diff-side"><div className="diff-title">Bản đề xuất</div>{editingFields ? <textarea rows={6} value={normalizedDraft} onChange={event => setNormalizedDraft(event.target.value)} /> : <pre>{output.normalized_text}</pre>}</div>
            </div>
            {output.normalization_reviewed_by_sal && <p className="muted">Bản chuẩn hóa đã được SAL chỉnh sửa và lưu thành phiên bản review mới.</p>}
            {output.normalization_changes.length > 0 ? (
              <ul>{output.normalization_changes.map((change, index) => <li key={index}>{change.before} → {change.after} <span className="muted">({change.reason})</span></li>)}</ul>
            ) : <p className="muted">{output.normalization_reviewed_by_sal ? 'Các đề xuất AI cũ đã được thay bằng bản SAL duyệt.' : 'Không đề xuất thay đổi nội dung.'}</p>}
            {output.ambiguous_source_spans?.length > 0 && <p role="alert">Đoạn nguồn mơ hồ được giữ nguyên để SAL xác minh: {output.ambiguous_source_spans.map(span => `“${span}”`).join('; ')}</p>}
          </section>

          <section className="card">
            <h3>Phân loại và ưu tiên</h3>
            {output.service_type === 'UNKNOWN' && <p role="alert">Cần hỏi khách chọn loại dịch vụ trước khi tạo yêu cầu: vận tải, thuê xe hay kho trung chuyển.</p>}
            <p>Dịch vụ: {editingFields ? <select value={serviceDraft} onChange={event => setServiceDraft(event.target.value)}>{Object.entries(SERVICE_NAMES).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select> : <strong>{SERVICE_NAMES[output.service_type]}</strong>} · độ tin cậy {(output.service_type_confidence * 100).toFixed(0)}%</p>
            <p>Ý định: {editingFields ? <select value={intentDraft} onChange={event => setIntentDraft(event.target.value)}>{Object.entries(INTENT_NAMES).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select> : <strong>{INTENT_NAMES[output.intent]}</strong>} · độ tin cậy {(output.intent_confidence * 100).toFixed(0)}%</p>
            {output.conflicting_fields?.length > 0 && <p role="alert">Field cần SAL xác minh do có thông tin mâu thuẫn: {output.conflicting_fields.map(name => FIELD_NAMES[name] || name).join(', ')}</p>}
            {Object.keys(output.field_conflicts || {}).length > 0 && <ul>{Object.entries(output.field_conflicts).map(([name, values]) => <li key={name}><strong>{FIELD_NAMES[name] || name}:</strong> hồ sơ đang có {show(values.current)}; nội dung mới nêu {show(values.proposed)}.</li>)}</ul>}
            <p>Ưu tiên: <strong>{PRIORITY_NAMES[output.priority.level]}</strong></p>
            {output.priority.reasons.length > 0 && <p className="muted">Căn cứ: {output.priority.reasons.join(', ')}</p>}
          </section>

          <section className="card">
            <h3>Gợi ý thông tin liên hệ</h3>
            {Object.keys(data.contact_evidence || {}).length ? <ul>{Object.entries(data.contact_evidence).map(([key, item]) => <li key={key}><strong>{CONTACT_NAMES[key] || key}:</strong> {item.value} <span className="muted">(nguồn: “{item.source_text}”)</span> <button type="button" className="btn ghost" onClick={() => { setContact({ ...contact, [key]: item.value }); setEditingFields(true); }}>Dùng gợi ý</button></li>)}</ul> : <p className="muted">Không tìm thấy số điện thoại/email/người liên hệ trong nội dung.</p>}
            <p className="muted">{data.pending_action?.status === 'PENDING' && data.pending_action.method === 'POST'
              ? 'Thông tin liên hệ sẽ được cập nhật trong đề xuất POST đang chờ SAL xác nhận.'
              : 'Thông tin liên hệ chỉ nằm trong form, không lưu trong kết quả AI. Nếu cần dùng thay đổi này, hãy phân tích lại yêu cầu.'}</p>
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
            <div className="actions">
              <button type="button" className="btn ghost" onClick={copyHandoff}>Sao chép bản bàn giao</button>
              {copyStatus && <span className="muted">{copyStatus}</span>}
            </div>
          </section>

          <ReviewPanel result={data.result} labels={RESULT_LABELS}
                       editable={['handoff_summary', 'unclear_points']}
                       onEdit={corrected => persistReview({
                         handoff_summary: corrected.handoff_summary,
                         unclear_points: corrected.unclear_points,
                       })}
                       onUpdated={result => setData({ ...data, result })} />
          {data.pending_action && <PendingActionCard action={data.pending_action} />}
        </>
      )}
    </div>
  );
}

import { useMemo, useState } from 'react';
import { ai } from '../api.js';

const RECORD_TYPES = [
  ['TRIP', 'Chuyến vận tải'], ['RENTAL', 'Hồ sơ thuê xe'], ['WAREHOUSE', 'Lô kho'],
  ['ORDER', 'Đơn dịch vụ'], ['QUOTE', 'Báo giá'],
];
const DOCUMENT_TYPES = [
  'QUOTE', 'CUSTOMER_APPROVAL', 'DELIVERY_PROOF', 'WAREHOUSE_RECEIPT', 'RENTAL_HANDOVER',
  'INVOICE', 'PAYMENT_PROOF', 'INCIDENT_REPORT', 'OTHER', 'UNKNOWN',
];

const POLL_MS = 2000;
const POLL_LIMIT = 150; // khoảng 5 phút

async function waitForRun(code, onUpdate) {
  for (let i = 0; i < POLL_LIMIT; i += 1) {
    await new Promise(resolve => setTimeout(resolve, POLL_MS));
    const data = await ai.documentRun(code);
    onUpdate(data.run);
    if (data.run.status === 'SUCCEEDED') return data;
    if (data.run.status === 'FAILED') throw new Error(`Phân tích nền thất bại (${data.run.error_code || 'không rõ lỗi'}).`);
  }
  throw new Error('Phân tích nền vẫn đang chạy. Mở lại màn hình sau để xem kết quả.');
}

export default function DocumentDesk() {
  const [file, setFile] = useState(null);
  const [uploaded, setUploaded] = useState(null);
  const [latestRun, setLatestRun] = useState(null);
  const [analysisKey, setAnalysisKey] = useState(null);
  const [recordType, setRecordType] = useState('');
  const [recordCode, setRecordCode] = useState('');
  const [incident, setIncident] = useState('');
  const [externalApproved, setExternalApproved] = useState(false);
  const [result, setResult] = useState(null);
  const [corrections, setCorrections] = useState({});
  const [summaryEdits, setSummaryEdits] = useState({});
  const [reviewMessage, setReviewMessage] = useState('');
  const [noteMessage, setNoteMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const previewUrl = useMemo(() => uploaded ? `/ai/documents/${uploaded.code}/content` : '', [uploaded]);

  const onUpload = async event => {
    event.preventDefault();
    if (!file) return;
    setBusy(true); setError(''); setResult(null);
    try { setUploaded(await ai.uploadDocument(file)); setLatestRun(null); setAnalysisKey(null); }
    catch (e) { setError(e.message); }
    finally { setBusy(false); }
  };

  const onAnalyze = async () => {
    if (!uploaded) return;
    setBusy(true); setError(''); setResult(null);
    const key = analysisKey || crypto.randomUUID();
    setAnalysisKey(key);
    try {
      const analyzed = await ai.analyzeDocument({
        document_code: uploaded.code,
        record_type: recordType || null,
        record_code: recordCode.trim() || null,
        incident_description: incident.trim() || null,
        external_data_approved: externalApproved,
      }, key);
      let final = analyzed;
      if (analyzed.background) {
        // AI-NFR-03: chứng từ dài chạy nền; hỏi trạng thái tới khi xong, giữ nguyên khóa nếu người dùng bấm lại.
        setLatestRun(analyzed.run);
        final = await waitForRun(analyzed.run.code, run => setLatestRun(run));
      }
      setResult(final);
      setLatestRun(final.run || null);
      setAnalysisKey(null);
      setCorrections({}); setSummaryEdits({}); setReviewMessage(''); setNoteMessage('');
    } catch (e) {
      setError(e.message);
      try {
        const currentRun = (await ai.documentRuns(uploaded.code)).items?.[0] || null;
        setLatestRun(currentRun);
        if (!currentRun || currentRun.request_key !== key || currentRun.status === 'FAILED') setAnalysisKey(null);
      } catch { /* keep original error */ }
    }
    finally { setBusy(false); }
  };

  const sendFeedback = async decision => {
    if (!result?.result) return;
    setBusy(true); setError('');
    try {
      const editedPoints = (extraction?.summary_points || []).map((point, i) => ({
        ...point, text: Object.hasOwn(summaryEdits, i) ? summaryEdits[i] : point.text,
      }));
      const corrected = decision === 'EDIT' ? { fields: corrections, summary_points: editedPoints } : null;
      if (decision === 'EDIT' && !Object.keys(corrections).length && !Object.keys(summaryEdits).length) {
        setError('Hãy sửa ít nhất một trường trước khi gửi phản hồi.');
        return;
      }
      await ai.feedback(result.result.code, {
        decision, result_version: result.result.result_version, corrected,
      });
      setReviewMessage(decision === 'ACCEPT' ? 'Đã ghi nhận: chấp nhận.' :
        decision === 'REJECT' ? 'Đã ghi nhận: từ chối.' : 'Đã ghi nhận các trường đã sửa.');
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  };

  const saveInternalNote = async () => {
    if (!uploaded || !result?.result || !extraction?.summary_points?.length) return;
    setBusy(true); setError(''); setNoteMessage('');
    try {
      const summary_points = extraction.summary_points.map((point, i) => ({
        ...point, text: Object.hasOwn(summaryEdits, i) ? summaryEdits[i].trim() : point.text,
      }));
      if (summary_points.some(point => !point.text)) {
        setError('Mỗi ý ghi chú cần có nội dung.');
        return;
      }
      const saved = await ai.saveDocumentNote(uploaded.code, {
        result_code: result.result.code, summary_points,
      });
      setNoteMessage(`Đã lưu ghi chú AI nội bộ ${saved.code}; bản ghi được lưu trong kho AI.`);
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  };

  const extraction = result?.extraction;
  const isImage = uploaded?.content_type?.startsWith('image/');

  return (
    <section className="idp-page">
      <header className="page-head">
        <div><p className="eyebrow">AI3 · IDP-01 / IDP-02 / IDP-04</p><h1>Xử lý chứng từ thông minh</h1>
          <p className="muted">Tải PDF/JPG/PNG lên kho AI riêng để trích xuất, so với hồ sơ và tạo tóm tắt có vùng nguồn.</p></div>
      </header>

      <div className="idp-layout">
        <div className="card idp-controls">
          <form onSubmit={onUpload}>
            <label className="field-label" htmlFor="idp-file">Chọn chứng từ (tối đa 5 MB)</label>
            <input id="idp-file" type="file" accept="application/pdf,image/jpeg,image/png"
              onChange={e => { setFile(e.target.files?.[0] || null); setUploaded(null); setResult(null); }} />
            <button className="btn primary" disabled={!file || busy}>{busy ? 'Đang xử lý…' : 'Tải lên dịch vụ AI'}</button>
          </form>

          {uploaded && <div className="idp-file-meta"><strong>{uploaded.original_name}</strong>
            <span>{uploaded.code} · {(uploaded.size_bytes / 1024).toFixed(0)} KB</span></div>}
          {latestRun && <p className="muted small">Lần chạy {latestRun.code}: {latestRun.status} · lần thử {latestRun.attempt_no}/3
            {latestRun.error_code ? ` · ${latestRun.error_code}` : ''}</p>}

          <div className="idp-divider" />
          <label className="field-label" htmlFor="idp-record-type">Đối chiếu hồ sơ (tùy chọn)</label>
          <select id="idp-record-type" value={recordType} onChange={e => setRecordType(e.target.value)}>
            <option value="">Không đối chiếu</option>
            {RECORD_TYPES.map(([v, label]) => <option key={v} value={v}>{label}</option>)}
          </select>
          <input value={recordCode} onChange={e => setRecordCode(e.target.value)} disabled={!recordType}
            placeholder="Mã hồ sơ, ví dụ TRP-000001" />

          <label className="field-label" htmlFor="idp-incident">Mô tả sự cố liên quan (tùy chọn)</label>
          <textarea id="idp-incident" rows="4" maxLength={3000} value={incident}
            onChange={e => setIncident(e.target.value)} placeholder="Chỉ nhập thông tin cần tóm tắt cùng chứng từ." />

          <label className="idp-consent"><input type="checkbox" checked={externalApproved}
            onChange={e => setExternalApproved(e.target.checked)} />
            Tôi xác nhận đã che/loại bỏ dữ liệu cá nhân không cần thiết và có quyền gửi tệp tới Gemini nếu dịch vụ đang dùng Gemini.</label>
          <button className="btn primary" onClick={onAnalyze} disabled={!uploaded || busy}>
            {busy ? 'Đang phân tích…' : 'Phân loại và phân tích'}
          </button>
          {error && <p className="error-text" role="alert">{error}</p>}
          {result?.result && <p className="muted small">Mã kết quả: {result.result.code} · Phiên bản được lưu để truy vết</p>}
        </div>

        <div className="idp-preview card">
          <h2>Chứng từ gốc</h2>
          {!uploaded ? <p className="muted">Tải tệp lên để xem trước.</p> : isImage ?
            <img className="idp-image" src={previewUrl} alt="Ảnh chứng từ đã tải lên" /> :
            <iframe className="idp-pdf" src={previewUrl} title="Xem trước PDF chứng từ" />}
          {uploaded && <p className="muted small">Tệp chỉ được lưu trong kho AI riêng; không tạo hay cập nhật dữ liệu nghiệp vụ.</p>}
        </div>
      </div>

      {extraction && <div className="idp-results">
        <section className="card">
          <div className="idp-section-head"><h2>Phân loại</h2>
            <select aria-label="Sửa loại chứng từ" value={Object.hasOwn(corrections, 'document_type') ? corrections.document_type : extraction.document_type}
              onChange={e => setCorrections(prev => ({ ...prev, document_type: e.target.value }))}>
              {DOCUMENT_TYPES.map(type => <option key={type} value={type}>{type}</option>)}
            </select>
            <span className="muted">Độ tin cậy {(extraction.classification_confidence * 100).toFixed(0)}%</span></div>
          <div className="idp-fields">
            {(extraction.fields || []).map((field, i) => <article className="idp-field" key={`${field.name}-${i}`}>
              <div><strong>{field.name}</strong><input aria-label={`Sửa ${field.name}`} className="idp-correction"
                value={Object.hasOwn(corrections, field.name) ? corrections[field.name] : (field.value ?? '')}
                placeholder={field.value == null ? 'Chưa đọc được' : ''}
                onChange={e => setCorrections(prev => ({ ...prev, [field.name]: e.target.value }))} />
                <span className="muted small">Tin cậy {(field.confidence * 100).toFixed(0)}%</span></div>
              <div className="idp-source"><strong>Nguồn</strong>
                <span>{field.source?.page ? `Trang ${field.source.page}` : 'Trang chưa xác định'}</span>
                <q>{field.source?.excerpt || 'Không có đoạn trích nguồn'}</q>
                {field.source?.x != null && <span className="muted small">Vùng ảnh: x {field.source.x.toFixed(2)}, y {field.source.y.toFixed(2)}, w {field.source.width?.toFixed(2) ?? '—'}, h {field.source.height?.toFixed(2) ?? '—'}</span>}
              </div>
            </article>)}
            {!extraction.fields?.length && <p className="muted">Không có trường nào đọc được; kiểm tra tệp hoặc dùng lại bằng tay.</p>}
          </div>
          {extraction.items?.length > 0 && <div className="idp-items">
            <h3>Dòng hàng</h3>
            {extraction.items.map((item, i) => <article className="idp-item" key={`item-${i}`}>
              {['description', 'quantity', 'unit', 'unit_price_vnd', 'amount_vnd', 'kilometers'].map(key => {
                const correctionKey = `items.${i}.${key}`;
                return <label key={key}>{key}<input className="idp-correction"
                  value={Object.hasOwn(corrections, correctionKey) ? corrections[correctionKey] : (item[key] ?? '')}
                  placeholder={item[key] == null ? 'Chưa đọc được' : ''}
                  onChange={e => setCorrections(prev => ({ ...prev, [correctionKey]: e.target.value }))} />
                </label>;
              })}
              <div className="idp-source"><strong>Nguồn dòng hàng</strong>
                <span>{item.source?.page ? `Trang ${item.source.page}` : 'Trang chưa xác định'} · tin cậy {(item.confidence * 100).toFixed(0)}%</span>
                <q>{item.source?.excerpt || 'Không có đoạn trích nguồn'}</q>
              </div>
            </article>)}
          </div>}
          {extraction.unreadable_fields?.length > 0 && <div className="idp-warning"><strong>Trường chưa đọc được</strong>
            <ul>{extraction.unreadable_fields.map((x, i) => <li key={i}>{x}</li>)}</ul></div>}
        </section>

        <section className="card">
          <div className="idp-section-head"><h2>Kiểm tra hồ sơ</h2><span className={`badge ${extraction.checks?.consistent === true ? 'good' : 'warn'}`}>
            {extraction.checks?.consistent === true ? 'Không thấy lệch' : extraction.checks?.consistent === false ? 'Cần kiểm tra' : 'Chưa đủ dữ liệu đối chiếu'}</span></div>
          <p className="muted">Đầy đủ: {extraction.checks?.completeness} · Template: {extraction.checks?.template?.template_id || 'chưa cấu hình'}
            {extraction.checks?.template?.version ? ` v${extraction.checks.template.version}` : ''}
            · Dung sai số tiền: {extraction.checks?.amount_tolerance_vnd?.toLocaleString('vi-VN')} VND</p>
          {extraction.checks?.classification_review && <p className="idp-warning">Độ tin cậy phân loại thấp; cần xác nhận loại chứng từ.</p>}
          {extraction.quality_warnings?.length > 0 && <div className="idp-warning"><strong>Chất lượng ảnh cần xem lại</strong>
            <ul>{extraction.quality_warnings.map(x => <li key={x}>{x}</li>)}</ul></div>}
          {extraction.checks?.completeness === 'PROFILE_NOT_CONFIGURED' &&
            <p className="idp-warning">Chưa có checklist bắt buộc cho loại chứng từ này. Nhờ Process Owner chốt profile trước khi kết luận chứng từ đầy đủ.</p>}
          {extraction.checks?.completeness === 'TEMPLATE_OUT_OF_SCOPE' &&
            <p className="idp-warning">Template hiện hành không áp dụng cho vai trò của bạn; chưa thể kết luận tính đầy đủ.</p>}
          {extraction.checks?.template_fields?.optional?.length > 0 &&
            <p className="muted">Trường tùy chọn theo template: {extraction.checks.template_fields.optional.join(', ')}</p>}
          {extraction.checks?.warnings?.length ? extraction.checks.warnings.map((w, i) => <div className="idp-warning" key={i}>
            <strong>{w.rule} · {w.field}</strong><p>{w.message}</p>
            <div>Trên chứng từ: <b>{w.document_value}</b> · Hồ sơ: <b>{w.record_value}</b></div>
            <small>Nguồn: {w.source?.excerpt || 'Không xác định'}</small></div>) : !extraction.checks?.record_checked ?
            <p className="muted">Chưa chọn hồ sơ core để đối chiếu.</p> : extraction.checks?.comparable_fields === 0 ?
            <p className="muted">Chưa trích xuất được trường có tên tương ứng để so với hồ sơ.</p> :
            <p className="muted">Không phát hiện trường trùng tên có giá trị khác trong hồ sơ đã đọc.</p>}
          {extraction.checks?.blocking_issues?.map((issue, i) => <div className="idp-warning" role="alert" key={`block-${i}`}>
            <strong>{issue.severity} · {issue.field}</strong><p>{issue.message}</p>
          </div>)}
          {extraction.checks?.confidence_review?.map((review, i) => <div className="idp-warning" key={`confidence-${i}`}>
            <strong>{review.rule} · {review.field}</strong><p>{review.message}</p>
            <small>Tin cậy {(review.confidence * 100).toFixed(0)}% · ngưỡng duyệt {(review.threshold * 100).toFixed(0)}%</small>
          </div>)}
          {extraction.checks?.missing_or_unreadable_fields?.length > 0 && <p className="idp-warning">Cần kiểm tra: {extraction.checks.missing_or_unreadable_fields.join(', ')}</p>}
        </section>

        <section className="card">
          <h2>Tóm tắt chứng từ và sự cố</h2>
          {(extraction.summary_points || []).map((point, i) => <article className="idp-summary-point" key={i}>
            <label className="field-label" htmlFor={`idp-summary-${i}`}>Ý tóm tắt {i + 1}</label>
            <textarea id={`idp-summary-${i}`} rows="2" maxLength="500"
              value={Object.hasOwn(summaryEdits, i) ? summaryEdits[i] : point.text}
              onChange={e => setSummaryEdits(prev => ({ ...prev, [i]: e.target.value }))} />
            <small>Nguồn {point.source?.page ? `trang ${point.source.page}` : ''}: {point.source?.excerpt || 'Không xác định'}</small>
          </article>)}
          {!extraction.summary_points?.length && <p className="muted">Không đủ căn cứ để tạo tóm tắt có nguồn.</p>}
          <p className="muted small">Tóm tắt chỉ ghi dữ kiện; không kết luận nguyên nhân hay trách nhiệm.</p>
        </section>
      </div>}

      {result?.result && <section className="card idp-review">
        <div><h2>Đánh giá kết quả</h2><p className="muted">Sửa giá trị ở trên trước khi gửi “Sửa”. Phản hồi chỉ được lưu trong dịch vụ AI.</p></div>
        <div className="idp-review-actions">
          <button className="btn primary" disabled={busy} onClick={() => sendFeedback('ACCEPT')}>Chấp nhận</button>
          <button className="btn" disabled={busy || (!Object.keys(corrections).length && !Object.keys(summaryEdits).length)} onClick={() => sendFeedback('EDIT')}>Gửi bản sửa</button>
          <button className="btn" disabled={busy || !extraction?.summary_points?.length} onClick={saveInternalNote}>Lưu ghi chú nội bộ</button>
          <button className="btn ghost" disabled={busy} onClick={() => sendFeedback('REJECT')}>Từ chối</button>
        </div>
        {reviewMessage && <p className="muted" role="status">{reviewMessage}</p>}
        {noteMessage && <p className="muted" role="status">{noteMessage}</p>}
      </section>}
    </section>
  );
}

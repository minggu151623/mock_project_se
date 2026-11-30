// Quy tắc hoặc tài liệu làm căn cứ cho một kết luận: mã, nguồn và diễn giải ngắn.
export default function RuleCites({ cites, title = 'Căn cứ' }) {
  if (!cites?.length) return null;
  return (
    <div className="cites">
      <div className="label">{title}</div>
      <ul>
        {cites.map((c, i) => (
          <li key={`${c.ref}-${i}`}>
            <span className="code">{c.ref}</span> <span className="muted">· {c.source}</span>
            {c.text && <div className="small">{c.text}</div>}
          </li>
        ))}
      </ul>
    </div>
  );
}

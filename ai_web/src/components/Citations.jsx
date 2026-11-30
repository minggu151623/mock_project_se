// Nguồn của kết quả AI: mã tài liệu, phiên bản, mục/đoạn, hoặc mã hồ sơ core.
export default function Citations({ sources }) {
  if (!sources?.length) return null;
  return (
    <div className="citations">
      <div className="label">Nguồn</div>
      <ul>
        {sources.map((s, i) => {
          const item = typeof s === 'string' ? { label: s } : s;
          return (
            <li key={i}>
              {item.url ? <a href={item.url} target="_blank" rel="noreferrer">{item.label}</a> : item.label}
              {item.version && <span className="muted"> · bản {item.version}</span>}
              {item.section && <span className="muted"> · {item.section}</span>}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

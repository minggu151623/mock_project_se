export default function Home({ me, onOpen }) {
  return (
    <div>
      <h1>Tính năng AI của bạn</h1>
      <p className="muted">Mọi kết quả là đề xuất. Bạn quyết định chấp nhận, sửa hay bỏ qua.</p>
      {me.features.length === 0 && <p>Vai trò của bạn chưa có tính năng AI nào.</p>}
      <div className="grid">
        {me.features.map(f => (
          <button key={f.name} className="card feature" disabled={!f.enabled} onClick={() => onOpen(f.name)}>
            <strong>{f.title}</strong>
            <span className="muted small">{f.name} · mức {f.automation_level} · phần {f.owner}</span>
            {!f.enabled && <span className="chip chip-rejected">Đang tắt</span>}
          </button>
        ))}
      </div>
    </div>
  );
}

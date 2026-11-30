// So sánh song song bản gốc và bản AI đề xuất, tô phần thêm/bớt theo từ.

function tokens(text) {
  return String(text ?? '').split(/(\s+)/).filter(t => t !== '');
}

// LCS theo từ. Văn bản quá dài thì chỉ hiện hai bên, không tô.
function diff(a, b) {
  if (a.length * b.length > 250000) return null;
  const dp = Array.from({ length: a.length + 1 }, () => new Array(b.length + 1).fill(0));
  for (let i = a.length - 1; i >= 0; i--) {
    for (let j = b.length - 1; j >= 0; j--) {
      dp[i][j] = a[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
    }
  }
  const left = [];
  const right = [];
  let i = 0;
  let j = 0;
  while (i < a.length && j < b.length) {
    if (a[i] === b[j]) {
      left.push([a[i], 'same']);
      right.push([b[j], 'same']);
      i++; j++;
    } else if (dp[i + 1][j] >= dp[i][j + 1]) {
      left.push([a[i++], 'del']);
    } else {
      right.push([b[j++], 'add']);
    }
  }
  while (i < a.length) left.push([a[i++], 'del']);
  while (j < b.length) right.push([b[j++], 'add']);
  return { left, right };
}

function Side({ title, parts, raw }) {
  return (
    <div className="diff-side">
      <div className="diff-title">{title}</div>
      <pre>
        {parts ? parts.map(([t, kind], k) => <span key={k} className={`d-${kind}`}>{t}</span>) : raw}
      </pre>
    </div>
  );
}

export default function DiffView({ before, after, beforeTitle = 'Bản gốc', afterTitle = 'AI đề xuất' }) {
  const a = typeof before === 'string' ? before : JSON.stringify(before, null, 2);
  const b = typeof after === 'string' ? after : JSON.stringify(after, null, 2);
  const result = diff(tokens(a), tokens(b));
  return (
    <div className="diff">
      <Side title={beforeTitle} parts={result?.left} raw={a} />
      <Side title={afterTitle} parts={result?.right} raw={b} />
    </div>
  );
}

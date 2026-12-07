import { useEffect, useState } from 'react';
import { ArrowUpRight } from 'lucide-react';
import { aiLink } from '../staff/navigation';
import { aiApi, aiMe, featureOn, inboxCounts } from './assist';
import './ai.css';

// Việc trợ lý đang chờ người dùng, hiện ngay trên bàn làm việc. Chỉ đọc danh sách đã có, không gọi model.
export default function AiInbox({ me, revision }) {
  const [counts, setCounts] = useState(null);
  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const profile = await aiMe(me.username);
        const pending = await aiApi('/pending-actions?status=PENDING', { user: me.username });
        const issues = featureOn(profile, 'waa05_daily_reconcile')
          ? await aiApi('/waa/reconcile/issues?status=OPEN', { user: me.username }).catch(() => null) : null;
        if (active) setCounts({ ...inboxCounts(pending, issues), reconcile: Boolean(issues) });
      } catch {
        if (active) setCounts(null);
      }
    })();
    return () => { active = false; };
  }, [me.username, revision]);

  if (!counts) return null;
  return <div className="ai-inbox">
    <a href={aiLink()} target="_blank" rel="noreferrer" className={counts.proposals ? 'has-count' : ''}><b>{counts.proposals}</b><span>Đề xuất của trợ lý chờ bạn xác nhận</span><ArrowUpRight size={14}/></a>
    {counts.reconcile && <a href={aiLink('waa05_daily_reconcile')} target="_blank" rel="noreferrer" className={counts.exceptions ? 'has-count' : ''}><b>{counts.exceptions}</b><span>Ngoại lệ đối soát còn mở hôm nay</span><ArrowUpRight size={14}/></a>}
  </div>;
}

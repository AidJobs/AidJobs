'use client';

import { useEffect, useState, useCallback } from 'react';
import { RefreshCw, CheckCircle, AlertCircle, Database as DatabaseIcon, Activity, TrendingUp, Network } from 'lucide-react';
import { adminErrorMessage, COUNT_LABELS, healthScore as computeHealthScore, recentActivity, type RecentActivity } from '@/lib/admin/status';
import { adminDateTime } from '@/lib/dates';

type DbStatus = {
  ok: boolean;
  row_counts?: {
    jobs: number;
    active_jobs?: number;
    sources: number;
  };
  source_breakdown?: Array<{
    source_id: string;
    org_name: string;
    job_count: number;
  }>;
  error?: string;
};

type Toast = {
  id: number;
  message: string;
  type: 'success' | 'error';
};

export default function AdminPage() {
  const [dbStatus, setDbStatus] = useState<DbStatus | null>(null);
  const [activity, setActivity] = useState<RecentActivity | null>(null);
  const [loading, setLoading] = useState(true);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [crawlerStatus, setCrawlerStatus] = useState<any>(null);

  const addToast = (message: string, type: 'success' | 'error') => {
    const id = Date.now();
    setToasts(prev => [...prev, { id, message, type }]);
    setTimeout(() => {
      setToasts(prev => prev.filter(t => t.id !== id));
    }, 5000);
  };

  // Helper to avoid dumping full HTML/error pages into the UI
  const sanitizeErrorText = (status: number, raw: string | null | undefined) => {
    if (!raw) return `Request failed with status ${status}`;
    const trimmed = raw.trim();
    // If the backend returned HTML (e.g. a 404 page with CSS like "--bg: 255 255 255"),
    // don't show the entire document in the UI – just a concise message.
    if (trimmed.startsWith('<!DOCTYPE') || trimmed.startsWith('<html') || trimmed.includes('--bg')) {
      return `Request failed with status ${status}.`;
    }
    // Limit very long messages
    if (trimmed.length > 300) {
      return `${trimmed.slice(0, 300)}…`;
    }
    return trimmed;
  };

  const fetchStatus = useCallback(async () => {
    setLoading(true);
    try {
      const [dbRes, crawlRes, logsBody] = await Promise.all([
        // The counts and the per-source list are admin-only; the public /api/db/status answers only {ok}.
        fetch('/api/admin/db/status', { credentials: 'include', cache: 'no-store' }),
        fetch('/api/admin/crawl/status').catch(() => null), // May fail if not authenticated
        fetch('/api/admin/crawl/logs?limit=5', { credentials: 'include', cache: 'no-store' })
          .then((res) => res.json())
          .catch(() => null),
      ]);
      setActivity(recentActivity(logsBody));

      if (!dbRes.ok) {
        const rawText = await dbRes.text().catch(() => '');
        const safeMessage = sanitizeErrorText(dbRes.status, adminErrorMessage(rawText) ?? rawText);
        console.error('DB status error:', dbRes.status);
        setDbStatus({ ok: false, error: `HTTP ${dbRes.status}: ${safeMessage}` });
      } else {
        try {
          const dbData = await dbRes.json();
          setDbStatus(dbData);
        } catch (err) {
          console.error('Failed to parse DB status:', err);
          setDbStatus({ ok: false, error: 'Invalid response from database status endpoint' });
        }
      }

      if (crawlRes && crawlRes.ok) {
        const crawlData = await crawlRes.json();
        setCrawlerStatus(crawlData.data || crawlData);
      } else if (crawlRes && !crawlRes.ok) {
        // Log but don't fail the entire status fetch if crawler status fails
        console.warn('Crawler status unavailable:', crawlRes.status);
        setCrawlerStatus(null); // Clear stale data
      } else if (crawlRes === null) {
        // Request failed, clear stale data
        setCrawlerStatus(null);
      }
    } catch (error) {
      console.error('Failed to fetch status:', error);
      addToast('Failed to fetch status', 'error');
      setDbStatus({ ok: false, error: error instanceof Error ? error.message : 'Unknown error' });
      setActivity({ state: 'error' });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchStatus();
  }, [fetchStatus]);

  if (loading) {
    return (
      <div className="h-full flex items-center justify-center bg-white">
        <div className="text-[#86868B] text-body">Loading admin panel...</div>
      </div>
    );
  }

  const healthScore = computeHealthScore(dbStatus, crawlerStatus);
  // Soft, elegant colors: mint green (80-100%), soft amber (50-79%), soft coral (0-49%)
  const healthColor = healthScore >= 80 ? '#34D399' : healthScore >= 50 ? '#FCD34D' : '#F87171';

  return (
    <>
      <div className="h-full p-4 overflow-y-auto">
        <div className="max-w-7xl mx-auto">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h1 className="text-title font-semibold text-[#1D1D1F] mb-1">Dashboard</h1>
              <p className="text-caption text-[#86868B]">System overview and status</p>
            </div>
            <button
              onClick={fetchStatus}
              disabled={loading}
              className="w-8 h-8 flex items-center justify-center rounded-lg bg-[#F5F5F7] hover:bg-[#E5E5E7] disabled:opacity-50 disabled:cursor-not-allowed transition-colors relative group"
            >
              <RefreshCw className={`w-4 h-4 text-[#86868B] ${loading ? 'animate-spin' : ''}`} />
              <span className="absolute right-0 top-full mt-2 px-2 py-1 bg-[#1D1D1F] text-white text-xs rounded opacity-0 group-hover:opacity-100 pointer-events-none whitespace-nowrap transition-opacity z-50">
                Refresh status
              </span>
            </button>
          </div>

          {/* System Health Score - Elegant Circle */}
          <div className="bg-white border border-[#D2D2D7] rounded-lg p-4 mb-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Activity className="w-4 h-4 text-[#86868B]" />
                <h2 className="text-body-lg font-semibold text-[#1D1D1F]">System Health</h2>
              </div>
              <div className="flex items-center gap-3">
                <div className="text-right">
                  <div className="text-2xl font-semibold text-[#1D1D1F]">{healthScore}%</div>
                  <div className="text-caption text-[#86868B]">Overall</div>
                </div>
                <div className="w-12 h-12 rounded-full border-4 border-[#F5F5F7] flex items-center justify-center relative" style={{
                  borderTopColor: healthColor,
                  borderRightColor: healthColor,
                  transform: `rotate(${(healthScore / 100) * 360 - 90}deg)`,
                  transition: 'transform 0.3s ease-apple'
                }}>
                  <div className="w-8 h-8 rounded-full bg-white"></div>
                </div>
              </div>
            </div>
          </div>

          {/* Quick Stats and Recent Activity */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 mb-4">
            {/* Quick Stats */}
            <div className="bg-white border border-[#D2D2D7] rounded-lg p-4">
              <div className="flex items-center gap-2 mb-3">
                <TrendingUp className="w-4 h-4 text-[#86868B]" />
                <h2 className="text-body-lg font-semibold text-[#1D1D1F]">Quick Stats</h2>
              </div>
              <div className="space-y-2">
                <div className="flex justify-between items-center">
                  <span className="text-caption text-[#86868B]" title={COUNT_LABELS.openOnSiteHelp}>{COUNT_LABELS.openOnSite}</span>
                  <span className="text-body font-semibold text-[#1D1D1F]">
                    {dbStatus?.row_counts?.active_jobs ?? 0}
                  </span>
                </div>
                <div className="flex justify-between items-center">
                  <span className="text-caption text-[#86868B]">{COUNT_LABELS.allRecords}</span>
                  <span className="text-body font-semibold text-[#1D1D1F]">
                    {dbStatus?.row_counts?.jobs || 0}
                  </span>
                </div>
                <div className="flex justify-between items-center">
                  <span className="text-caption text-[#86868B]">{COUNT_LABELS.sources}</span>
                  <span className="text-body font-semibold text-[#1D1D1F]">
                    {dbStatus?.row_counts?.sources || 0}
                  </span>
                </div>
              </div>
            </div>

            {/* Recent Activity */}
            <div className="bg-white border border-[#D2D2D7] rounded-lg p-4">
              <div className="flex items-center gap-2 mb-3">
                <Activity className="w-4 h-4 text-[#86868B]" />
                <h2 className="text-body-lg font-semibold text-[#1D1D1F]">Recent Activity</h2>
              </div>
              <div className="space-y-2">
                <div className="text-caption-sm text-[#86868B]">Latest crawl runs</div>
                {!activity || activity.state === 'error' ? (
                  <div className="text-caption text-[#FF3B30]">Could not load recent crawls.</div>
                ) : activity.state === 'empty' ? (
                  <div className="text-caption text-[#86868B]">No crawl runs yet.</div>
                ) : (
                  activity.runs.map((run) => (
                    <div key={run.id} className="flex items-start gap-3">
                      <div
                        className={`w-2 h-2 mt-1.5 rounded-full flex-shrink-0 ${
                          run.status === 'ok' || run.status === 'success'
                            ? 'bg-[#30D158]'
                            : run.status === 'fail' || run.status === 'error'
                            ? 'bg-[#FF3B30]'
                            : 'bg-[#FF9500]'
                        }`}
                      ></div>
                      <div className="flex-1 min-w-0">
                        <div className="text-caption text-[#1D1D1F] truncate">
                          {run.org_name || 'Unnamed'} · {run.status}
                        </div>
                        <div className="text-caption text-[#86868B]">
                          {adminDateTime(run.ran_at)} · found {run.found}, new {run.inserted}, updated {run.updated}
                        </div>
                      </div>
                    </div>
                  ))
                )}
              </div>
          </div>
        </div>

          {/* Status Cards Grid */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {/* Database Status */}
            <div className="bg-white border border-[#D2D2D7] rounded-lg p-4">
              <div className="flex items-center justify-between mb-3">
                <div className="flex items-center gap-2">
                  <DatabaseIcon className="w-4 h-4 text-[#86868B]" />
                  <h2 className="text-body-lg font-semibold text-[#1D1D1F]">Database</h2>
                </div>
                {dbStatus?.ok ? (
                  <div className="w-2 h-2 bg-[#30D158] rounded-full relative group" title="Connected">
                    <span className="absolute bottom-full left-1/2 -translate-x-1/2 mb-2 px-2 py-1 bg-[#1D1D1F] text-white text-xs rounded opacity-0 group-hover:opacity-100 pointer-events-none whitespace-nowrap transition-opacity">
                      Connected
                    </span>
                  </div>
                ) : (
                  <div className="relative group">
                    <AlertCircle className="w-4 h-4 text-[#FF3B30]" />
                    <span className="absolute bottom-full left-1/2 -translate-x-1/2 mb-2 px-2 py-1 bg-[#1D1D1F] text-white text-xs rounded opacity-0 group-hover:opacity-100 pointer-events-none whitespace-nowrap transition-opacity">
                      Disconnected
                    </span>
                  </div>
                )}
              </div>
              {dbStatus?.ok ? (
                <div className="space-y-2">
                  <div className="flex justify-between items-center">
                    <span className="text-caption text-[#86868B]">{COUNT_LABELS.allRecords}</span>
                    <span className="text-2xl font-semibold text-[#1D1D1F]">
                      {dbStatus.row_counts?.jobs || 0}
                    </span>
                  </div>
                  {dbStatus.row_counts?.active_jobs !== undefined && (
                    <div className="flex justify-between items-center">
                      <span className="text-caption text-[#86868B]" title={COUNT_LABELS.openOnSiteHelp}>{COUNT_LABELS.openOnSite}</span>
                      <span className="text-body-lg font-semibold text-[#0071E3]">
                        {dbStatus.row_counts.active_jobs}
                      </span>
                    </div>
                  )}
                  <div className="flex justify-between items-center">
                    <span className="text-caption text-[#86868B]">{COUNT_LABELS.sources}</span>
                    <span className="text-2xl font-semibold text-[#1D1D1F]">
                      {dbStatus.row_counts?.sources || 0}
                    </span>
                  </div>
                  {dbStatus.source_breakdown && dbStatus.source_breakdown.length > 0 && (
                    <div className="pt-2 border-t border-[#D2D2D7] mt-2">
                      <div className="text-caption text-[#86868B] mb-1.5" title={COUNT_LABELS.openOnSiteHelp}>{COUNT_LABELS.openBySource}</div>
                      <div className="space-y-1 max-h-32 overflow-y-auto">
                        {dbStatus.source_breakdown.map((source) => (
                          <div key={source.source_id} className="flex justify-between items-center">
                            <span className="text-caption-sm text-[#86868B] truncate flex-1 mr-2">
                              {source.org_name || 'Unnamed'}
                            </span>
                            <span className="text-caption font-semibold text-[#1D1D1F] flex-shrink-0">
                              {source.job_count}
                            </span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              ) : (
                <div className="text-caption text-[#FF3B30]">
                  {dbStatus?.error || 'Database not available'}
                </div>
              )}
            </div>

            {/* Crawler Status */}
            <div className="bg-white border border-[#D2D2D7] rounded-lg p-4">
              <div className="flex items-center justify-between mb-3">
                <div className="flex items-center gap-2">
                  <Network className="w-4 h-4 text-[#86868B]" />
                  <h2 className="text-body-lg font-semibold text-[#1D1D1F]">Crawler</h2>
                </div>
                {crawlerStatus?.running ? (
                  <div className="w-2 h-2 bg-[#30D158] rounded-full relative group">
                    <span className="absolute bottom-full left-1/2 -translate-x-1/2 mb-2 px-2 py-1 bg-[#1D1D1F] text-white text-xs rounded opacity-0 group-hover:opacity-100 pointer-events-none whitespace-nowrap transition-opacity">
                      Running
                    </span>
                  </div>
                ) : (
                  <div className="w-2 h-2 bg-[#D2D2D7] rounded-full relative group">
                    <span className="absolute bottom-full left-1/2 -translate-x-1/2 mb-2 px-2 py-1 bg-[#1D1D1F] text-white text-xs rounded opacity-0 group-hover:opacity-100 pointer-events-none whitespace-nowrap transition-opacity">
                      Stopped
                    </span>
                  </div>
                )}
              </div>
              {crawlerStatus ? (
                <div className="space-y-2">
                  <div className="flex justify-between items-center">
                    <span className="text-caption text-[#86868B]">Active</span>
                    <span className="text-2xl font-semibold text-[#1D1D1F]">
                      {crawlerStatus.in_flight || 0}
                    </span>
                  </div>
                  <div className="flex justify-between items-center">
                    <span className="text-caption text-[#86868B]">Queued</span>
                    <span className="text-2xl font-semibold text-[#1D1D1F]">
                      {crawlerStatus.due_count || 0}
                    </span>
                  </div>
                  <div className="flex justify-between items-center">
                    <span className="text-caption text-[#86868B]">Locked</span>
                    <span className="text-2xl font-semibold text-[#1D1D1F]">
                      {crawlerStatus.locked || 0}
                    </span>
                  </div>
                </div>
              ) : (
                <div className="text-caption text-[#86868B]">
                  Crawler status unavailable
                </div>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* Toasts */}
      <div className="fixed bottom-4 right-4 space-y-2 z-50">
        {toasts.map(toast => (
          <div
            key={toast.id}
            className={`px-4 py-3 rounded-lg shadow-lg text-white text-body-sm max-w-sm animate-slide-in ${
              toast.type === 'success' ? 'bg-[#30D158]' : 'bg-[#FF3B30]'
            }`}
          >
            {toast.message}
          </div>
        ))}
      </div>
    </>
  );
}

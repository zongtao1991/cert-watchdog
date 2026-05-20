export interface CheckResult {
  name: string;
  category: string;
  target: string;
  expire_at: string | null;
  days_remaining: number | null;
  level: string;
  level_label: string;
  error: string | null;
  extra: Record<string, unknown>;
}

export interface CheckHistory {
  id: number;
  check_time: string;
  category: string;
  name: string;
  target: string;
  expire_at: string | null;
  days_remaining: number | null;
  level: string;
  error: string | null;
  extra: string | null;
}

export interface PushLog {
  id: number;
  push_time: string;
  success: boolean;
  total_items: number;
  pushed_items: number;
  error_message: string | null;
  min_level: string;
}

export interface Summary {
  total: number;
  by_level: Record<string, number>;
  by_category: Record<string, number>;
  abnormal: number;
  earliest_expiry: {
    name: string;
    expire_at: string | null;
    days_remaining: number | null;
  } | null;
}

export interface StatusResponse {
  timestamp: number;
  results: CheckResult[];
  summary: Summary;
}

export interface HistoryResponse {
  total: number;
  limit: number;
  offset: number;
  items: CheckHistory[];
}

export interface PushLogsResponse {
  total: number;
  limit: number;
  offset: number;
  items: PushLog[];
}

export interface StatisticsResponse {
  current: {
    by_level: Record<string, number>;
    by_category: Record<string, number>;
    total: number;
    abnormal: number;
  } | null;
  history: {
    total_records: number;
    level_stats: Record<string, number>;
    category_stats: Record<string, number>;
    latest_check_time: string | null;
  };
  unique_targets: Array<{
    name: string;
    category: string;
    target: string;
  }>;
}

export interface ConfigVersion {
  id: number;
  version_time: string;
  comment: string | null;
}

export const AlertLevelMap: Record<string, { label: string; color: string; emoji: string }> = {
  critical: { label: '已过期', color: 'red', emoji: '🔴' },
  urgent: { label: '紧急', color: 'orange', emoji: '🟠' },
  warning: { label: '警告', color: 'gold', emoji: '🟡' },
  notice: { label: '注意', color: 'blue', emoji: '🔵' },
  ok: { label: '正常', color: 'green', emoji: '✅' },
};

export const CategoryMap: Record<string, { label: string; icon: string }> = {
  tls: { label: 'TLS/HTTPS', icon: '🌐' },
  k8s: { label: 'Kubernetes', icon: '☸️' },
  domain: { label: '域名', icon: '🏷️' },
};

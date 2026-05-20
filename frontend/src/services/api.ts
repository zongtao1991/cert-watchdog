import type {
  StatusResponse,
  HistoryResponse,
  PushLogsResponse,
  StatisticsResponse,
} from '../types';

const API_BASE = '/api';

async function request<T>(url: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${url}`, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...options?.headers,
    },
  });

  if (!response.ok) {
    const errorText = await response.text();
    throw new Error(`API Error: ${response.status} - ${errorText}`);
  }

  return response.json() as Promise<T>;
}

export const api = {
  getStatus: async (): Promise<StatusResponse> => {
    return request<StatusResponse>('/status');
  },

  getHistory: async (params?: {
    limit?: number;
    offset?: number;
    name?: string;
    category?: string;
    level?: string;
  }): Promise<HistoryResponse> => {
    const queryParams = new URLSearchParams();
    if (params?.limit !== undefined) queryParams.set('limit', params.limit.toString());
    if (params?.offset !== undefined) queryParams.set('offset', params.offset.toString());
    if (params?.name) queryParams.set('name', params.name);
    if (params?.category) queryParams.set('category', params.category);
    if (params?.level) queryParams.set('level', params.level);

    const queryString = queryParams.toString();
    return request<HistoryResponse>(`/history${queryString ? `?${queryString}` : ''}`);
  },

  getStatistics: async (): Promise<StatisticsResponse> => {
    return request<StatisticsResponse>('/statistics');
  },

  getPushLogs: async (params?: {
    limit?: number;
    offset?: number;
    success?: boolean;
  }): Promise<PushLogsResponse> => {
    const queryParams = new URLSearchParams();
    if (params?.limit !== undefined) queryParams.set('limit', params.limit.toString());
    if (params?.offset !== undefined) queryParams.set('offset', params.offset.toString());
    if (params?.success !== undefined) queryParams.set('success', params.success.toString());

    const queryString = queryParams.toString();
    return request<PushLogsResponse>(`/push-logs${queryString ? `?${queryString}` : ''}`);
  },

  getConfig: async (): Promise<Record<string, unknown>> => {
    return request<Record<string, unknown>>('/config');
  },

  updateConfig: async (config: Record<string, unknown>): Promise<{ success: boolean; message: string }> => {
    return request<{ success: boolean; message: string }>('/config', {
      method: 'PUT',
      body: JSON.stringify(config),
    });
  },

  triggerCheck: async (pushFeishu = false): Promise<StatusResponse> => {
    return request<StatusResponse>('/check', {
      method: 'POST',
      body: JSON.stringify({ push_feishu: pushFeishu }),
    });
  },

  refresh: async (): Promise<StatusResponse & { success: boolean; message: string; is_checking?: boolean }> => {
    return request<StatusResponse & { success: boolean; message: string; is_checking?: boolean }>('/refresh', {
      method: 'POST',
    });
  },

  getConfigVersions: async (params?: {
    limit?: number;
    offset?: number;
  }): Promise<{ items: Array<{ id: number; version_time: string; comment: string | null }> }> => {
    const queryParams = new URLSearchParams();
    if (params?.limit !== undefined) queryParams.set('limit', params.limit.toString());
    if (params?.offset !== undefined) queryParams.set('offset', params.offset.toString());

    const queryString = queryParams.toString();
    return request<{ items: Array<{ id: number; version_time: string; comment: string | null }> }>(
      `/config/versions${queryString ? `?${queryString}` : ''}`
    );
  },
};

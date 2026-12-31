import type { PerformanceData } from '../store/useStore';

export type PerformanceSource = 'virtual' | 'real';

export const performancePath = (source: PerformanceSource) =>
  source === 'virtual' ? '/api/virtual/performance' : '/api/performance';

async function readResponse<T>(url: string, read: (response: Response) => Promise<T>, signal?: AbortSignal): Promise<T> {
  const controller = new AbortController();
  const abort = () => controller.abort();
  signal?.addEventListener('abort', abort, { once: true });
  if (signal?.aborted) controller.abort();
  const timeout = setTimeout(abort, 30000);
  try {
    const response = await fetch(url, { signal: controller.signal });
    if (!response.ok) throw new Error(`조회에 실패했습니다 (HTTP ${response.status}). 다시 시도해 주세요.`);
    return await read(response);
  } catch (error) {
    if (controller.signal.aborted) throw new Error('조회 시간이 초과되었거나 취소되었습니다. 다시 시도해 주세요.');
    if (error instanceof TypeError) throw new Error('서버에 연결하지 못했습니다. 연결 상태를 확인하고 다시 시도해 주세요.');
    throw error;
  } finally {
    clearTimeout(timeout);
    signal?.removeEventListener('abort', abort);
  }
}

export async function loadPerformance(base: string, source: PerformanceSource, capital: number | null, signal?: AbortSignal): Promise<PerformanceData> {
  if (capital !== null && (!Number.isFinite(capital) || capital <= 0)) throw new Error('초기 투자금은 0보다 큰 USD 금액이어야 합니다.');
  const query = capital === null ? '' : `?initial_capital=${encodeURIComponent(capital)}`;
  return readResponse(base + performancePath(source) + query, async response => {
    const data = await response.json();
    const totalFields = ['total_trades', 'total_profit', 'win_rate', 'risk_reward_ratio', 'profit_factor', 'max_consecutive_losses', 'mdd', 'cagr', 'initial_capital'];
    const strategyFields = ['total_trades', 'total_profit', 'win_rate', 'risk_reward_ratio'];
    if (!data?.total_metrics || !data.strategy_metrics || Array.isArray(data.strategy_metrics)
      || typeof data.strategy_metrics !== 'object'
      || totalFields.some(key => !Number.isFinite(data.total_metrics[key]))
      || Object.values(data.strategy_metrics).some(metrics => !metrics || strategyFields.some(key => !Number.isFinite((metrics as Record<string, unknown>)[key])))) {
      throw new Error('성과 응답 형식이 올바르지 않습니다. 다시 시도해 주세요.');
    }
    return data as PerformanceData;
  }, signal);
}

export function virtualTradesCsv(rows: Record<string, unknown>[]): string {
  const keys = Array.from(new Set(rows.flatMap(row => Object.keys(row))));
  const cell = (value: unknown) => {
    let text = value == null ? '' : typeof value === 'object' ? JSON.stringify(value) : String(value);
    if (typeof value === 'string' && /^[\s]*[=+@-]/.test(text)) text = "'" + text;
    return '"' + text.replace(/"/g, '""') + '"';
  };
  return '\uFEFF' + [keys.map(cell).join(','), ...rows.map(row => keys.map(key => cell(row[key])).join(','))].join('\r\n');
}

export async function loadTradeCsv(base: string, source: PerformanceSource): Promise<string> {
  if (source === 'real') return readResponse(base + '/api/trades/export', response => response.text());
  return readResponse(base + '/api/virtual/history', async response => {
    const rows = await response.json();
    if (!Array.isArray(rows) || rows.some(row => !row || typeof row !== 'object' || Array.isArray(row))) throw new Error('거래 내역 응답 형식이 올바르지 않습니다.');
    if (!rows.length) throw new Error('다운로드할 가상 거래 내역이 없습니다.');
    return virtualTradesCsv(rows);
  });
}

import React, { useState, useEffect } from 'react';
import { API_BASE } from '../store/useStore';
import type { PerformanceData } from '../store/useStore';
import { loadPerformance, loadTradeCsv } from '../services/performance';
import type { PerformanceSource } from '../services/performance';
import './PerformanceStats.css';

const PerformanceStats: React.FC = () => {
  const [source, setSource] = useState<PerformanceSource>('virtual');
  const [initialCapital, setInitialCapital] = useState('');
  const [appliedCapital, setAppliedCapital] = useState<number | null>(null);
  const [reload, setReload] = useState(0);
  const [result, setResult] = useState<{ key: string; data?: PerformanceData; error?: string } | null>(null);
  const [inputError, setInputError] = useState('');
  const [exportError, setExportError] = useState('');
  const [exporting, setExporting] = useState(false);
  const requestKey = `${source}:${appliedCapital}:${reload}`;

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    loadPerformance(API_BASE, source, appliedCapital, controller.signal)
      .then(data => { if (active) setResult({ key: requestKey, data }); })
      .catch(error => { if (active) setResult({ key: requestKey, error: error instanceof Error ? error.message : '성과 조회에 실패했습니다.' }); });
    return () => { active = false; controller.abort(); };
  }, [source, appliedCapital, requestKey]);

  const handleExport = async () => {
    setExporting(true);
    setExportError('');
    try {
      const csv = await loadTradeCsv(API_BASE, source);
      const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8;' }));
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = `${source}_trades.csv`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) {
      setExportError(error instanceof Error ? error.message : '다운로드에 실패했습니다.');
    } finally { setExporting(false); }
  };

  const handleCalculate = () => {
    const capital = initialCapital.trim() === '' ? null : Number(initialCapital);
    if (capital !== null && (!Number.isFinite(capital) || capital <= 0)) {
      setInputError('초기 투자금은 0보다 큰 USD 금액을 입력해 주세요.');
      return;
    }
    setInputError('');
    setAppliedCapital(capital);
    setReload(value => value + 1);
  };

  const currentResult = result?.key === requestKey ? result : null;
  const performanceData = currentResult?.data;
  const total_metrics = performanceData?.total_metrics;
  const strategy_metrics = performanceData?.strategy_metrics ?? {};
  const sourceLabel = source === 'virtual' ? '가상 매매' : '실전 거래 기록';
  const money = (value: number) => value.toLocaleString('en-US', { style: 'currency', currency: 'USD' });

  return (
    <div className="perf-container">
      <div className="perf-header">
        <div style={{display: 'flex', alignItems: 'center', gap: '15px'}}>
          <h2>성과 요약 📈</h2>
          <button onClick={handleExport} disabled={exporting || !performanceData || !total_metrics?.total_trades} style={{background: '#3b82f6', color: 'white', border: 'none', padding: '6px 12px', borderRadius: '4px', cursor: 'pointer', fontSize: '13px', fontWeight: 'bold'}}>{exporting ? '다운로드 준비 중…' : `⬇️ ${sourceLabel} CSV 다운로드`}</button>
        </div>
        <div className="capital-input-group">
          <label htmlFor="capital-input">초기 투자금(USD):</label>
          <input 
            id="capital-input"
            type="number" 
            value={initialCapital}
            onChange={(e) => setInitialCapital(e.target.value)}
            min="0.01"
            step="any"
            placeholder="USD 금액 입력"
          />
          <button onClick={handleCalculate} className="calc-btn">조회 / 계산</button>
        </div>
      </div>

      <div className="performance-source">
        <label htmlFor="performance-source">조회할 기록</label>
        <select id="performance-source" value={source} disabled={exporting} onChange={event => {
          setSource(event.target.value as PerformanceSource);
          setInitialCapital(''); setAppliedCapital(null); setInputError(''); setExportError('');
        }}>
          <option value="virtual">가상 매매 (포워드)</option>
          <option value="real">실전 거래 기록</option>
        </select>
      </div>
      <p className="performance-note">{sourceLabel}의 청산 기록 기준입니다. 부분 익절도 별도 건수로 집계되며, 보유 중 평가손익과 수수료·슬리피지는 포함하지 않습니다.</p>
      {source === 'virtual' && <p className="performance-note">집계 기준일: 2026-09-10 · 기존 기록의 가격 정확성은 별도 검증이 필요합니다.</p>}
      <p className="performance-note">금액은 USD입니다. 초기 투자금을 입력하면 실현손익 기준 CAGR·MDD를 표시합니다. 원화를 자동 환산하지 않습니다.</p>
      {inputError && <p role="alert">{inputError}</p>}
      {exportError && <p role="alert">{exportError}</p>}
      {!currentResult && <p role="status" className="perf-loading">{sourceLabel} 성과를 불러오는 중입니다…</p>}
      {currentResult?.error && <div role="alert"><p>{currentResult.error}</p><button className="calc-btn" onClick={() => setReload(value => value + 1)}>다시 시도</button></div>}
      {total_metrics?.total_trades === 0 && <p role="status">{sourceLabel}의 청산 기록이 없습니다. 다른 기록 유형도 확인해 주세요.</p>}
      {total_metrics && total_metrics.total_trades > 0 && <>
      <p>조회된 청산 기록: <strong>{total_metrics.total_trades}건</strong></p>
      <div className="metrics-grid">
        <div className="metric-card">
          <div className="metric-title">CAGR (실현손익 기준)</div>
          <div className={`metric-value ${total_metrics.cagr >= 0 ? 'positive' : 'negative'}`}>
            {appliedCapital === null ? '초기 투자금 입력 필요' : `${total_metrics.cagr.toFixed(2)}%`}
          </div>
        </div>
        
        <div className="metric-card">
          <div className="metric-title">MDD (실현손익 기준)</div>
          <div className="metric-value negative">
            {appliedCapital === null ? '초기 투자금 입력 필요' : `-${total_metrics.mdd.toFixed(2)}%`}
          </div>
        </div>
        
        <div className="metric-card">
          <div className="metric-title">실현손익 합계</div>
          <div className={`metric-value ${total_metrics.total_profit >= 0 ? 'positive' : 'negative'}`}>
            {money(total_metrics.total_profit)}
          </div>
        </div>
        
        <div className="metric-card">
          <div className="metric-title">이익 청산 비율</div>
          <div className="metric-value neutral">
            {total_metrics.win_rate.toFixed(1)}%
          </div>
        </div>
        
        <div className="metric-card">
          <div className="metric-title">Profit Factor</div>
          <div className="metric-value neutral">
            {total_metrics.profit_factor === 999.9 ? '∞' : total_metrics.profit_factor.toFixed(2)}
          </div>
        </div>
        
        <div className="metric-card">
          <div className="metric-title">평균 손익비</div>
          <div className="metric-value neutral">
            {total_metrics.risk_reward_ratio === 999.9 ? '∞' : total_metrics.risk_reward_ratio.toFixed(2)}
          </div>
        </div>
      </div>

      <div className="strategy-section">
        <h3>🔥 전략별 통계 비교</h3>
        {Object.keys(strategy_metrics).length === 0 ? (
          <p className="no-strategy">기록된 전략 데이터가 없습니다.</p>
        ) : (
          <div className="strategy-grid">
            {Object.entries(strategy_metrics).map(([strategy, metrics]) => (
              <div key={strategy} className="strategy-card">
                <h4>{strategy || '미분류 전략'}</h4>
                <div className="s-metric">
                  <span>청산 건수:</span> <strong>{metrics.total_trades}건</strong>
                </div>
                <div className="s-metric">
                  <span>이익 청산 비율:</span> <strong>{metrics.win_rate.toFixed(1)}%</strong>
                </div>
                <div className="s-metric">
                  <span>손익비:</span> <strong>{metrics.risk_reward_ratio === 999.9 ? '∞' : metrics.risk_reward_ratio.toFixed(2)}</strong>
                </div>
                <div className="s-metric">
                  <span>총 수익:</span> 
                  <strong className={metrics.total_profit >= 0 ? 'positive' : 'negative'}>
                    {money(metrics.total_profit)}
                  </strong>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
      </>}
    </div>
  );
};

export default PerformanceStats;

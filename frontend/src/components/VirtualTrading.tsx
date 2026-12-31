import React, { useState, useEffect } from 'react';
import { useStore, OwnedAsset } from '../store/useStore';
import './PortfolioTable.css'; 
import './PerformanceStats.css'; 

const VirtualTrading: React.FC = () => {
  const { 
    virtualPortfolio, 
    isLoadingVirtualPortfolio,
    fetchVirtualPortfolio, 
    updateVirtualAsset, 
    closeVirtualAsset,
    virtualPerformanceData,
    fetchVirtualPerformance,
    virtualHistory,
    isLoadingVirtualHistory,
    fetchVirtualHistory,
    minFactorScore,
    autoBuyEnabled,
    autoSellEnabled,
    takeProfitPct,
    trailingStopPct,
    maxPositions,
    fixedPositionAmount,
    fetchRiskRules,
    updateRiskRules
  } = useStore();

  const [closingAsset, setClosingAsset] = useState<OwnedAsset | null>(null);
  const [closeForm, setCloseForm] = useState({ sellPrice: 0, sellQuantity: 0, exitReason: 'Trailing Stop' });
  
  const [isAdding, setIsAdding] = useState(false);
  const [editForm, setEditForm] = useState<OwnedAsset | null>(null);
  const [initialCapital, setInitialCapital] = useState<number>(10000000);
  const [entryScoreDraft, setEntryScoreDraft] = useState<number>(minFactorScore);

  const [currentPage, setCurrentPage] = useState(1);
  const [historyPage, setHistoryPage] = useState(1);
  const [portfolioSortBy, setPortfolioSortBy] = useState<'pnl' | 'returnPct' | 'buyDate' | 'ticker'>('buyDate');
  const [portfolioSortDir, setPortfolioSortDir] = useState<'desc' | 'asc'>('desc');
  const [historySortBy, setHistorySortBy] = useState<'exitDate' | 'entryDate' | 'pnl' | 'returnPct' | 'ticker'>('exitDate');
  const [historySortDir, setHistorySortDir] = useState<'desc' | 'asc'>('desc');
  const ITEMS_PER_PAGE = 15;

  useEffect(() => {
    fetchVirtualPortfolio();
    fetchVirtualPerformance(initialCapital);
    fetchVirtualHistory();
    fetchRiskRules();
  }, [fetchVirtualPortfolio, fetchVirtualPerformance, fetchVirtualHistory, initialCapital, fetchRiskRules]);

  useEffect(() => {
    setEntryScoreDraft(minFactorScore);
  }, [minFactorScore]);

  const saveEntryScore = (score: number) => {
    const normalizedScore = Math.min(20, Math.max(0, Math.round(score)));
    setEntryScoreDraft(normalizedScore);
    if (normalizedScore !== minFactorScore) {
      void updateRiskRules({ min_factor_score: normalizedScore });
    }
  };

  const handleCloseInit = (asset: OwnedAsset) => {
    setClosingAsset(asset);
    setCloseForm({ sellPrice: asset.CurrentPrice || asset.AvgPrice || 0, sellQuantity: asset.Quantity, exitReason: 'Trailing Stop' });
  };

  const submitClose = async () => {
    if (!closingAsset) return;
    if (closeForm.sellQuantity <= 0 || closeForm.sellQuantity > closingAsset.Quantity) {
      alert(`매도 수량은 1부터 ${closingAsset.Quantity} 사이여야 합니다.`);
      return;
    }
    await closeVirtualAsset(closingAsset.Ticker, closeForm.sellPrice, closeForm.sellQuantity, closeForm.exitReason, closingAsset.Strategy || 'Virtual');
    setClosingAsset(null);
    fetchVirtualPerformance(initialCapital);
    fetchVirtualHistory();
  };

  const handleSave = async () => {
    if (editForm) {
      if (!editForm.Ticker.trim()) return alert("티커를 입력해주세요.");
      if (editForm.Quantity <= 0) return alert("수량은 1 이상이어야 합니다.");
      await updateVirtualAsset(editForm);
      setEditForm(null);
      setIsAdding(false);
    }
  };

  const handleDelete = async (ticker: string) => {
    if (window.confirm(`포트폴리오에서 ${ticker}를 삭제하시겠습니까? (거래 내역에 기록되지 않음)`)) {
      await updateVirtualAsset({ Ticker: ticker, Quantity: 0, AvgPrice: 0, PurchaseDate: '' });
    }
  };

  const handleAdd = () => {
    setIsAdding(true);
    setEditForm({ Ticker: '', Quantity: 0, AvgPrice: 0, PurchaseDate: new Date().toISOString().split('T')[0], Strategy: 'Virtual', setup: '', factor_score: 0 });
  };

  const portfolioSummary = virtualPortfolio.reduce((summary, asset) => {
    const quantity = asset.Quantity || 0;
    const averagePrice = asset.AvgPrice || 0;
    const currentPrice = asset.CurrentPrice && asset.CurrentPrice > 0 ? asset.CurrentPrice : averagePrice;
    const invested = averagePrice * quantity;
    const profit = (currentPrice - averagePrice) * quantity;

    summary.totalInvested += invested;
    summary.totalUnrealizedProfit += profit;
    if (profit > 0) {
      summary.profitableCount += 1;
      summary.profitableAmount += profit;
    } else if (profit < 0) {
      summary.losingCount += 1;
      summary.losingAmount += profit;
    }
    return summary;
  }, {
    totalInvested: 0,
    totalUnrealizedProfit: 0,
    profitableCount: 0,
    profitableAmount: 0,
    losingCount: 0,
    losingAmount: 0,
  });

  const formatUsd = (value: number) => `$${Math.abs(value).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

  const getAssetPnl = (asset: OwnedAsset) => {
    const qty = asset.Quantity || 0;
    const avg = asset.AvgPrice || 0;
    const cur = asset.CurrentPrice && asset.CurrentPrice > 0 ? asset.CurrentPrice : avg;
    const pnl = (cur - avg) * qty;
    const returnPct = avg > 0 ? ((cur - avg) / avg) * 100 : 0;
    return { pnl, returnPct, hasPrice: Boolean(asset.CurrentPrice && asset.CurrentPrice > 0) };
  };

  const sortedPortfolio = [...virtualPortfolio].sort((a, b) => {
    const dir = portfolioSortDir === 'desc' ? -1 : 1;
    if (portfolioSortBy === 'ticker') {
      return a.Ticker.localeCompare(b.Ticker) * dir;
    }
    if (portfolioSortBy === 'buyDate') {
      return String(a.PurchaseDate || '').localeCompare(String(b.PurchaseDate || '')) * dir;
    }
    const pa = getAssetPnl(a);
    const pb = getAssetPnl(b);
    if (portfolioSortBy === 'returnPct') {
      return (pa.returnPct - pb.returnPct) * dir;
    }
    return (pa.pnl - pb.pnl) * dir;
  });

  const sortedHistory = [...(virtualHistory || [])].sort((a: any, b: any) => {
    const dir = historySortDir === 'desc' ? -1 : 1;
    if (historySortBy === 'ticker') {
      return String(a.ticker || a.Ticker || '').localeCompare(String(b.ticker || b.Ticker || '')) * dir;
    }
    if (historySortBy === 'entryDate') {
      return String(a.entry_date || '').localeCompare(String(b.entry_date || '')) * dir;
    }
    if (historySortBy === 'exitDate') {
      return String(a.exit_date || '').localeCompare(String(b.exit_date || '')) * dir;
    }
    if (historySortBy === 'returnPct') {
      return ((Number(a.profit_rate) || 0) - (Number(b.profit_rate) || 0)) * dir;
    }
    return ((Number(a.profit_loss) || 0) - (Number(b.profit_loss) || 0)) * dir;
  });

  const totalPages = Math.ceil(sortedPortfolio.length / ITEMS_PER_PAGE);
  const startIndex = (currentPage - 1) * ITEMS_PER_PAGE;
  const paginatedPortfolio = sortedPortfolio.slice(startIndex, startIndex + ITEMS_PER_PAGE);

  const historyTotalPages = Math.ceil(sortedHistory.length / ITEMS_PER_PAGE);
  const historyStartIndex = (historyPage - 1) * ITEMS_PER_PAGE;
  const paginatedHistory = sortedHistory.slice(historyStartIndex, historyStartIndex + ITEMS_PER_PAGE);

  return (
    <div className="portfolio-container virtual-trading-container">
      
      {/* 0. Quick Filter Bar */}
      <div className="quick-filter-bar" style={{ backgroundColor: '#ffffff', padding: '24px', borderRadius: '12px', marginBottom: '24px', display: 'flex', flexDirection: 'column', gap: '20px', boxShadow: '0 4px 6px rgba(0,0,0,0.05)', border: '1px solid #e5e7eb' }}>
        <h3 style={{ margin: 0, fontSize: '1.2rem', color: '#111827', display: 'flex', alignItems: 'center', gap: '8px' }}>
          ⚙️ 자동 매매 및 필터 설정
        </h3>
        
        <div className="trade-settings-grid">
          {/* 매수 설정 */}
          <div style={{ padding: '16px', backgroundColor: '#f8fafc', borderRadius: '8px', border: '1px solid #e2e8f0' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px' }}>
              <strong style={{ color: '#334155' }}>[자동 매수]</strong>
              <label style={{ display: 'flex', alignItems: 'center', cursor: 'pointer' }}>
                <input type="checkbox" checked={autoBuyEnabled} onChange={(e) => updateRiskRules({ auto_buy_enabled: e.target.checked })} style={{ width: '18px', height: '18px', marginRight: '8px' }} />
                <span style={{ fontSize: '0.9rem', color: autoBuyEnabled ? '#10b981' : '#94a3b8', fontWeight: 'bold' }}>
                  {autoBuyEnabled ? `ON (${minFactorScore}점 이상 + 피벗 돌파 BUY)` : 'OFF'}
                </span>
              </label>
            </div>
            
            <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
              <label style={{ fontSize: '0.9rem', color: '#475569', minWidth: '110px' }}>최소 진입 점수:</label>
              <input
                type="range"
                min="0"
                max="20"
                step="1"
                value={entryScoreDraft}
                aria-label="자동매수 최소 진입 점수"
                onChange={(e) => setEntryScoreDraft(Number(e.target.value))}
                onPointerUp={(e) => saveEntryScore(Number(e.currentTarget.value))}
                onKeyUp={(e) => saveEntryScore(Number(e.currentTarget.value))}
                onBlur={(e) => saveEntryScore(Number(e.currentTarget.value))}
                style={{ flex: 1 }}
              />
              <span style={{ backgroundColor: '#10b981', color: 'white', padding: '2px 8px', borderRadius: '12px', fontSize: '0.85rem', fontWeight: 'bold' }}>{entryScoreDraft}점</span>
            </div>
            <div style={{ marginTop: '8px', fontSize: '0.78rem', color: '#64748b' }}>
              0~20점에서 선택할 수 있으며, 슬라이더를 놓으면 다음 자동매매 주기부터 적용됩니다.
            </div>
            <div style={{ marginTop: '6px', fontSize: '0.82rem', color: '#334155', fontWeight: 600 }}>
              종목당 최대 ${fixedPositionAmount.toLocaleString()} · 최대 {maxPositions}종목
            </div>
          </div>

          {/* 매도 설정 */}
          <div style={{ padding: '16px', backgroundColor: '#f8fafc', borderRadius: '8px', border: '1px solid #e2e8f0' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px' }}>
              <strong style={{ color: '#334155' }}>[자동 매도]</strong>
              <label style={{ display: 'flex', alignItems: 'center', cursor: 'pointer' }}>
                <input type="checkbox" checked={autoSellEnabled} onChange={(e) => updateRiskRules({ auto_sell_enabled: e.target.checked })} style={{ width: '18px', height: '18px', marginRight: '8px' }} />
                <span style={{ fontSize: '0.9rem', color: autoSellEnabled ? '#ef4444' : '#94a3b8', fontWeight: 'bold' }}>
                  {autoSellEnabled ? 'ON (조건 도달 시 즉시 청산)' : 'OFF'}
                </span>
              </label>
            </div>
            
            <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
              <div style={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: '8px' }}>
                <label style={{ fontSize: '0.9rem', color: '#475569', minWidth: '140px' }}>1차 익절(절반 매도):</label>
                <input type="number" value={takeProfitPct} onChange={(e) => updateRiskRules({ take_profit_pct: Number(e.target.value) })} style={{ width: '70px', padding: '4px 8px', borderRadius: '4px', border: '1px solid #cbd5e1' }} />
                <span style={{ fontSize: '0.9rem', color: '#64748b', whiteSpace: 'nowrap' }}>% 달성 시</span>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: '8px' }}>
                <label style={{ fontSize: '0.9rem', color: '#475569', minWidth: '140px' }}>잔여 이익폭 보존:</label>
                <input type="number" value={trailingStopPct} onChange={(e) => updateRiskRules({ trailing_stop_pct: Number(e.target.value) })} style={{ width: '70px', padding: '4px 8px', borderRadius: '4px', border: '1px solid #cbd5e1' }} />
                <span style={{ fontSize: '0.9rem', color: '#64748b', whiteSpace: 'nowrap' }}>% (진입가 초과 이익 기준)</span>
              </div>
              <div style={{ fontSize: '0.78rem', color: '#64748b' }}>
                손절 한도 최대 -5% 자동 보정 · +8% 이상 수익 시 고점 수익의 50% 방어선 자동 상향
              </div>
            </div>
          </div>
        </div>
      </div>
      
      {/* 1. 성과 요약 (Performance Stats) */}
      <div className="perf-container" style={{ marginBottom: '30px' }}>
        <div className="perf-header">
          <h2>포워드 테스트 (가상 매매) 성과 🧪</h2>
          <div className="capital-input-group">
            <label>초기 투자금(USD):</label>
            <input type="number" value={initialCapital} onChange={e => setInitialCapital(Number(e.target.value) || 0)} step="10000" min="1" />
            <button onClick={() => fetchVirtualPerformance(initialCapital)} className="calc-btn">조회</button>
          </div>
        </div>
        
        {virtualPerformanceData ? (
          <div className="metrics-grid">
            <div className="metric-card">
              <div className="metric-title">CAGR (연평균 수익률)</div>
              <div className={`metric-value ${virtualPerformanceData.total_metrics.cagr >= 0 ? 'positive' : 'negative'}`}>
                {virtualPerformanceData.total_metrics.cagr.toFixed(2)}%
              </div>
            </div>
            <div className="metric-card">
              <div className="metric-title">MDD (최대 낙폭)</div>
              <div className="metric-value negative">
                -{virtualPerformanceData.total_metrics.mdd.toFixed(2)}%
              </div>
            </div>
            <div className="metric-card">
              <div className="metric-title">총 누적 수익 (USD)</div>
              <div className={`metric-value ${virtualPerformanceData.total_metrics.total_profit >= 0 ? 'positive' : 'negative'}`}>
                {virtualPerformanceData.total_metrics.total_profit >= 0 ? '+' : '-'}{formatUsd(virtualPerformanceData.total_metrics.total_profit)}
              </div>
            </div>
            <div className="metric-card">
              <div className="metric-title">승률</div>
              <div className="metric-value neutral">{virtualPerformanceData.total_metrics.win_rate.toFixed(1)}%</div>
            </div>
          </div>
        ) : <p>성과 데이터 로딩 중...</p>}
      </div>

      {/* 2. 가상 포트폴리오 (Virtual Portfolio) */}
      <div className="portfolio-header" style={{ flexWrap: 'wrap', gap: '12px' }}>
        <h2>Virtual Portfolio</h2>
        <div style={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: '8px' }}>
          <label htmlFor="vp-sort" style={{ fontSize: '0.85rem', color: '#475569', fontWeight: 600 }}>정렬:</label>
          <select
            id="vp-sort"
            value={portfolioSortBy}
            onChange={(e) => { setPortfolioSortBy(e.target.value as any); setCurrentPage(1); }}
            style={{ padding: '6px 10px', borderRadius: '6px', border: '1px solid #cbd5e1', background: '#fff', fontSize: '0.85rem' }}
          >
            <option value="buyDate">매수 날짜순</option>
            <option value="pnl">평가 손익($)순</option>
            <option value="returnPct">수익률(%)순</option>
            <option value="ticker">종목명(알파벳)순</option>
          </select>
          <button
            type="button"
            onClick={() => { setPortfolioSortDir(d => d === 'desc' ? 'asc' : 'desc'); setCurrentPage(1); }}
            style={{ padding: '6px 10px', borderRadius: '6px', border: '1px solid #cbd5e1', background: '#f8fafc', cursor: 'pointer', fontSize: '0.85rem', fontWeight: 600 }}
          >
            {portfolioSortDir === 'desc' ? '▼ 내림차순' : '▲ 오름차순'}
          </button>
          <button className="add-btn" onClick={handleAdd} disabled={isAdding}>+ 수동 종목 편입</button>
        </div>
      </div>

      <div className="portfolio-summary" style={{ marginBottom: '15px' }}>
        <div className="summary-item">
          <span className="summary-label">총 가상 투자 금액</span>
          <span className="summary-value">{formatUsd(portfolioSummary.totalInvested)}</span>
        </div>
        <div className="summary-item">
          <span className="summary-label">보유 평가 손익 (미실현)</span>
          <span className={`summary-value ${portfolioSummary.totalUnrealizedProfit >= 0 ? 'profit-text' : 'loss-text'}`}>
            {portfolioSummary.totalUnrealizedProfit >= 0 ? '+' : '-'}{formatUsd(portfolioSummary.totalUnrealizedProfit)}
          </span>
        </div>
        {virtualPerformanceData && (
          <div className="summary-item">
            <span className="summary-label">전체 합산 순손익 (실현+평가)</span>
            <span className={`summary-value ${(virtualPerformanceData.total_metrics.total_profit + portfolioSummary.totalUnrealizedProfit) >= 0 ? 'profit-text' : 'loss-text'}`}>
              {(virtualPerformanceData.total_metrics.total_profit + portfolioSummary.totalUnrealizedProfit) >= 0 ? '+' : '-'}
              {formatUsd(virtualPerformanceData.total_metrics.total_profit + portfolioSummary.totalUnrealizedProfit)}
            </span>
          </div>
        )}
        <div className="summary-item summary-item-profit">
          <span className="summary-label">수익 종목 · {portfolioSummary.profitableCount}개</span>
          <span className="summary-value profit-text">+{formatUsd(portfolioSummary.profitableAmount)}</span>
        </div>
        <div className="summary-item summary-item-loss">
          <span className="summary-label">하락 종목 · {portfolioSummary.losingCount}개</span>
          <span className="summary-value loss-text">-{formatUsd(portfolioSummary.losingAmount)}</span>
        </div>
      </div>
      <div className="virtual-reporting-note">집계 기준일: 2026-09-10 · 기준일 이전 데이터는 합계와 성과 비율에서 제외</div>

      <div className="table-scroll virtual-table-scroll" role="region" aria-label="가상 포트폴리오 표" tabIndex={0}>
        <table className="portfolio-table">
          <thead>
            <tr>
              <th>Ticker</th>
              <th>Setup/Strategy</th>
              <th>Quantity</th>
              <th>Avg Price</th>
              <th>매수 금액</th>
              <th>Current Price</th>
              <th>평가 손익</th>
              <th>1차 목표가</th>
              <th>방어선 (Stop Price)</th>
              <th>Buy Score</th>
              <th>SPY/QQQ (Entry)</th>
              <th>Purchase Date</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {isAdding && editForm && (
              <tr>
                <td><input type="text" value={editForm.Ticker} onChange={e => setEditForm({ ...editForm, Ticker: e.target.value.toUpperCase() })} placeholder="AAPL" style={{width: '70px'}}/></td>
                <td><input type="text" value={editForm.setup || ''} onChange={e => setEditForm({ ...editForm, setup: e.target.value })} placeholder="VCP 등" style={{width: '90px'}}/></td>
                <td><input type="number" value={editForm.Quantity} onChange={e => setEditForm({ ...editForm, Quantity: parseInt(e.target.value) || 0 })} style={{width: '60px'}}/></td>
                <td><input type="number" value={editForm.AvgPrice} onChange={e => setEditForm({ ...editForm, AvgPrice: parseFloat(e.target.value) || 0 })} style={{width: '70px'}}/></td>
                <td>${((editForm.Quantity || 0) * (editForm.AvgPrice || 0)).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</td>
                <td>-</td>
                <td>-</td>
                <td>-</td>
                <td>-</td>
                <td><input type="number" value={editForm.factor_score || 0} onChange={e => setEditForm({ ...editForm, factor_score: parseFloat(e.target.value) || 0 })} style={{width: '60px'}}/></td>
                <td>-</td>
                <td><input type="date" value={editForm.PurchaseDate} onChange={e => setEditForm({ ...editForm, PurchaseDate: e.target.value })} /></td>
                <td>
                  <button className="save-btn" onClick={handleSave}>Save</button>
                  <button className="cancel-btn" onClick={() => setIsAdding(false)}>Cancel</button>
                </td>
              </tr>
            )}
            
            {isLoadingVirtualPortfolio && virtualPortfolio.length === 0 && !isAdding ? (
              <tr><td colSpan={13} className="no-data">⏳ 가상 포트폴리오를 불러오는 중입니다...</td></tr>
            ) : virtualPortfolio.length === 0 && !isAdding ? (
              <tr><td colSpan={13} className="no-data">가상 포트폴리오에 등록된 종목이 없습니다.</td></tr>
            ) : paginatedPortfolio.map(asset => {
              const { pnl, returnPct, hasPrice } = getAssetPnl(asset);
              return (
              <tr key={asset.Ticker}>
                <td className="ticker-col">{asset.Ticker}</td>
                <td><span className="strategy-badge">{asset.Strategy}</span></td>
                <td>{asset.Quantity}</td>
                <td>${(asset.AvgPrice || 0).toFixed(2)}</td>
                <td>${((asset.Quantity || 0) * (asset.AvgPrice || 0)).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</td>
                <td>{hasPrice ? `$${(asset.CurrentPrice || 0).toFixed(2)}` : <span style={{ color: '#9ca3af' }}>시세 없음</span>}</td>
                <td className={!hasPrice ? '' : pnl > 0 ? 'profit-text' : pnl < 0 ? 'loss-text' : ''}>
                  {!hasPrice ? '-' : `${pnl >= 0 ? '+' : '-'}${formatUsd(pnl)} (${returnPct >= 0 ? '+' : ''}${returnPct.toFixed(2)}%)`}
                </td>
                <td style={{ color: '#10b981' }}>{asset.target_price ? `$${asset.target_price.toFixed(2)}` : '-'}</td>
                <td style={{ color: '#ef4444' }}>{asset.stop_price ? `$${asset.stop_price.toFixed(2)}` : '-'}</td>
                <td>{asset.factor_score || '-'}</td>
                <td style={{ fontSize: '0.8rem', color: '#666' }}>
                  {asset.spy_entry ? `S: ${asset.spy_entry.toFixed(1)}` : '-'} / {asset.qqq_entry ? `Q: ${asset.qqq_entry.toFixed(1)}` : '-'}
                </td>
                <td>{asset.PurchaseDate}</td>
                <td style={{ display: 'flex', gap: '4px' }}>
                  <button className="close-btn" onClick={() => handleCloseInit(asset)} style={{ padding: '4px 8px', backgroundColor: '#8b5cf6', color: 'white', border: 'none', borderRadius: '4px', cursor: 'pointer' }}>수동 매도(Close)</button>
                  <button className="delete-btn" onClick={() => handleDelete(asset.Ticker)} style={{ padding: '4px 8px' }}>삭제</button>
                </td>
              </tr>
            )})}
          </tbody>
        </table>
      </div>
      
      {totalPages > 1 && (
        <div className="pagination" style={{ display: 'flex', justifyContent: 'center', gap: '8px', marginBottom: '40px' }}>
          <button 
            disabled={currentPage === 1} 
            onClick={() => setCurrentPage(p => Math.max(1, p - 1))}
            style={{ padding: '6px 12px', border: '1px solid #ccc', borderRadius: '4px', background: currentPage === 1 ? '#f3f4f6' : 'white', cursor: currentPage === 1 ? 'not-allowed' : 'pointer' }}
          >
            이전
          </button>
          <span style={{ padding: '6px 12px' }}>{currentPage} / {totalPages}</span>
          <button 
            disabled={currentPage === totalPages} 
            onClick={() => setCurrentPage(p => Math.min(totalPages, p + 1))}
            style={{ padding: '6px 12px', border: '1px solid #ccc', borderRadius: '4px', background: currentPage === totalPages ? '#f3f4f6' : 'white', cursor: currentPage === totalPages ? 'not-allowed' : 'pointer' }}
          >
            다음
          </button>
        </div>
      )}

      {/* 3. 거래 내역 (History) */}
      <div className="portfolio-header" style={{ marginTop: '20px', flexWrap: 'wrap', gap: '12px' }}>
        <h2>Virtual Trade History (종료된 매매 내역)</h2>
        <div style={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: '8px' }}>
          <label htmlFor="vh-sort" style={{ fontSize: '0.85rem', color: '#475569', fontWeight: 600 }}>정렬:</label>
          <select
            id="vh-sort"
            value={historySortBy}
            onChange={(e) => { setHistorySortBy(e.target.value as any); setHistoryPage(1); }}
            style={{ padding: '6px 10px', borderRadius: '6px', border: '1px solid #cbd5e1', background: '#fff', fontSize: '0.85rem' }}
          >
            <option value="exitDate">매도 날짜순</option>
            <option value="entryDate">매수 날짜순</option>
            <option value="pnl">실현 손익($)순</option>
            <option value="returnPct">수익률(%)순</option>
            <option value="ticker">종목명(알파벳)순</option>
          </select>
          <button
            type="button"
            onClick={() => { setHistorySortDir(d => d === 'desc' ? 'asc' : 'desc'); setHistoryPage(1); }}
            style={{ padding: '6px 10px', borderRadius: '6px', border: '1px solid #cbd5e1', background: '#f8fafc', cursor: 'pointer', fontSize: '0.85rem', fontWeight: 600 }}
          >
            {historySortDir === 'desc' ? '▼ 내림차순' : '▲ 오름차순'}
          </button>
        </div>
      </div>

      <div className="table-scroll" role="region" aria-label="가상 거래 내역 표" tabIndex={0}>
        <table className="portfolio-table">
          <thead>
            <tr>
              <th>Ticker</th>
              <th>Setup</th>
              <th>Score</th>
              <th>Entry / Exit Price</th>
              <th>Profit Rate (%)</th>
              <th>SPY (Entry ➔ Exit)</th>
              <th>QQQ (Entry ➔ Exit)</th>
              <th>Dates</th>
              <th>Exit Reason</th>
            </tr>
          </thead>
          <tbody>
            {isLoadingVirtualHistory && (virtualHistory || []).length === 0 ? (
              <tr><td colSpan={9} className="no-data">⏳ 가상 거래 내역을 불러오는 중입니다...</td></tr>
            ) : (virtualHistory || []).length === 0 ? (
              <tr><td colSpan={9} className="no-data">종료된 가상 거래 내역이 없습니다.</td></tr>
            ) : paginatedHistory.map((trade: any, idx: number) => {
              const spyChange = trade.spy_entry && trade.spy_exit ? ((trade.spy_exit - trade.spy_entry) / trade.spy_entry * 100).toFixed(2) : '-';
              const qqqChange = trade.qqq_entry && trade.qqq_exit ? ((trade.qqq_exit - trade.qqq_entry) / trade.qqq_entry * 100).toFixed(2) : '-';
              return (
              <tr key={`history-${trade.ticker || trade.Ticker || 'unknown'}-${idx}`}>
                <td className="ticker-col">{trade.ticker || trade.Ticker || '미상'}</td>
                <td><span className="strategy-badge">{trade.setup || trade.strategy || '-'}</span></td>
                <td>{trade.factor_score || '-'}</td>
                <td>${(trade.entry_price || 0).toFixed(2)} ➔ ${(trade.exit_price || 0).toFixed(2)}</td>
                <td className={(trade.profit_rate || 0) > 0 ? 'profit-text' : (trade.profit_rate || 0) < 0 ? 'loss-text' : ''}>
                  {(trade.profit_rate || 0) > 0 ? '+' : ''}{(trade.profit_rate || 0).toFixed(2)}%
                </td>
                <td style={{ fontSize: '0.85rem' }}>
                  {trade.spy_entry ? `${trade.spy_entry.toFixed(1)} ➔ ${trade.spy_exit?.toFixed(1) || '-'}` : '-'}
                  {spyChange !== '-' && <span style={{ marginLeft: '4px', color: parseFloat(spyChange) > 0 ? '#10b981' : '#ef4444' }}>({spyChange}%)</span>}
                </td>
                <td style={{ fontSize: '0.85rem' }}>
                  {trade.qqq_entry ? `${trade.qqq_entry.toFixed(1)} ➔ ${trade.qqq_exit?.toFixed(1) || '-'}` : '-'}
                  {qqqChange !== '-' && <span style={{ marginLeft: '4px', color: parseFloat(qqqChange) > 0 ? '#10b981' : '#ef4444' }}>({qqqChange}%)</span>}
                </td>
                <td style={{ fontSize: '0.85rem' }}>{trade.entry_date} ~ {trade.exit_date}</td>
                <td style={{ fontSize: '0.85rem' }}>{trade.exit_reason}</td>
              </tr>
            )})}
          </tbody>
        </table>
      </div>

      {historyTotalPages > 1 && (
        <div className="pagination" style={{ display: 'flex', justifyContent: 'center', gap: '8px', marginTop: '20px' }}>
          <button 
            disabled={historyPage === 1} 
            onClick={() => setHistoryPage(p => Math.max(1, p - 1))}
            style={{ padding: '6px 12px', border: '1px solid #ccc', borderRadius: '4px', background: historyPage === 1 ? '#f3f4f6' : 'white', cursor: historyPage === 1 ? 'not-allowed' : 'pointer' }}
          >
            이전
          </button>
          <span style={{ padding: '6px 12px' }}>{historyPage} / {historyTotalPages}</span>
          <button 
            disabled={historyPage === historyTotalPages} 
            onClick={() => setHistoryPage(p => Math.min(historyTotalPages, p + 1))}
            style={{ padding: '6px 12px', border: '1px solid #ccc', borderRadius: '4px', background: historyPage === historyTotalPages ? '#f3f4f6' : 'white', cursor: historyPage === historyTotalPages ? 'not-allowed' : 'pointer' }}
          >
            다음
          </button>
        </div>
      )}

      {closingAsset && (
        <div className="modal-overlay" style={{ position: 'fixed', top: 0, left: 0, right: 0, bottom: 0, backgroundColor: 'rgba(0,0,0,0.5)', display: 'flex', justifyContent: 'center', alignItems: 'center', zIndex: 1000 }}>
          <div className="modal-content" style={{ backgroundColor: 'white', padding: '24px', borderRadius: '8px', width: '400px', maxWidth: 'calc(100% - 24px)' }}>
            <h3>{closingAsset.Ticker} 가상 매도</h3>
            <div style={{ marginBottom: '12px' }}>
              <label>매도 가격 ($)</label>
              <input type="number" step="0.01" value={closeForm.sellPrice} onChange={(e) => setCloseForm({...closeForm, sellPrice: parseFloat(e.target.value) || 0})} style={{ width: '100%', padding: '8px' }} />
            </div>
            <div style={{ marginBottom: '12px' }}>
              <label>매도 수량 (보유: {closingAsset.Quantity})</label>
              <input type="number" value={closeForm.sellQuantity} onChange={(e) => setCloseForm({...closeForm, sellQuantity: parseInt(e.target.value) || 0})} style={{ width: '100%', padding: '8px' }} />
            </div>
            <div style={{ display: 'flex', gap: '10px', justifyContent: 'flex-end', marginTop: '20px' }}>
              <button onClick={() => setClosingAsset(null)} style={{ padding: '8px 16px', border: '1px solid #ccc', background: 'white', borderRadius: '4px' }}>취소</button>
              <button onClick={submitClose} style={{ padding: '8px 16px', border: 'none', background: '#ef4444', color: 'white', borderRadius: '4px', fontWeight: 'bold' }}>청산 확정</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export default VirtualTrading;

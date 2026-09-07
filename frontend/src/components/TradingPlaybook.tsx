import React from 'react';
import './TradingPlaybook.css';

interface Props {
  isOpen: boolean;
  onClose: () => void;
}

const TradingPlaybook: React.FC<Props> = ({ isOpen, onClose }) => {
  return (
    <div className={`playbook-overlay ${isOpen ? 'open' : ''}`} onClick={onClose}>
      <div className={`playbook-panel ${isOpen ? 'open' : ''}`} onClick={(e) => e.stopPropagation()}>
        <div className="playbook-header">
          <h2>AI 퀀트 대시보드 실전 매매 매뉴얼</h2>
          <button className="close-btn" onClick={onClose}>&times;</button>
        </div>
        
        <div className="playbook-content">
          <div className="principle-box">
            <h3>💡 먼저 확인할 원칙</h3>
            <p>
              이 시스템은 미너비니·쿨라매기 방식의 핵심 조건을 일봉 OHLCV로 정량화한 후보 검색 및 가상매매 도구입니다.<br/>
              <strong>수익을 보장하지 않으며, WATCH를 매수 신호로 해석하면 안 됩니다. 실제 진입은 BUY 상태와 위험 설정을 함께 확인하십시오.</strong>
            </p>
          </div>

          <div className="principle-box" style={{ marginTop: '16px', background: 'rgba(59, 130, 246, 0.1)', borderLeft: '4px solid #3b82f6' }}>
            <h3>🚦 신호 상태 읽는 법</h3>
            <ul style={{ paddingLeft: '20px', lineHeight: '1.6', fontSize: '0.95rem' }}>
              <li><strong>WAIT:</strong> 현재 정교화된 셋업 조건을 충족하지 않은 상태입니다.</li>
              <li><strong>WATCH:</strong> 구조는 형성됐지만 피벗 돌파·거래량·촉매 등 추가 확인이 남은 후보입니다. 자동매수 대상이 아닙니다.</li>
              <li><strong>BUY:</strong> 피벗을 실제로 돌파하고 셋업별 확인 조건을 충족한 상태입니다.</li>
              <li><strong>SELL:</strong> 목표가, 초기 손절 또는 트레일링 스탑 조건으로 청산된 상태입니다.</li>
            </ul>
          </div>

          <div className="track-box track-minervini">
            <h3>🛡️ 미너비니 Trend Template</h3>
            <p className="track-desc">VCP와 Pullback 후보는 먼저 장기 상승 추세 조건을 통과해야 합니다.</p>
            <ul>
              <li>현재가가 50·150·200일선 위</li>
              <li>50일선 &gt; 150일선 &gt; 200일선이며 200일선이 20거래일 전보다 상승</li>
              <li>52주 저점보다 최소 30% 높고 52주 고점의 25% 이내</li>
              <li><strong>주의:</strong> 시장 전체 종목이 필요한 RS 순위는 자동 계산하지 않으므로 별도 확인 항목입니다.</li>
            </ul>
          </div>

          <div className="track-box track-minervini">
            <h3>📐 미너비니 VCP · Power Play</h3>
            <ul>
              <li><strong>VCP:</strong> 최근 60거래일을 3개 구간으로 나눠 가격 변동폭이 차례로 감소하고 저점이 높아지는지 검사합니다.</li>
              <li><strong>VCP 거래량:</strong> 우측 구간의 거래량 고갈과 피벗 돌파일의 거래량 회복을 확인합니다.</li>
              <li><strong>Power Play:</strong> 약 8주 안에 저점 이후 100% 이상 상승하고, 5~25거래일 동안 25% 이내로 조정하며 거래량이 감소해야 합니다.</li>
              <li><strong>진입:</strong> WATCH에서는 대기하고, 피벗 위로 돌파해 BUY가 표시된 뒤에만 진입합니다.</li>
              <li><strong>Pullback Bounce:</strong> 미너비니에서 영감을 받은 보조 WATCH 전략이며 공식 VCP와 동일한 확정 매수 신호가 아닙니다.</li>
            </ul>
          </div>

          <div className="track-box track-qullamaggie">
            <h3>🏄‍♂️ 쿨라매기 Breakout</h3>
            <p className="track-desc">강한 선행 상승 뒤 질서 있게 쉬는 종목의 추세 재개를 탐지합니다.</p>
            <ul>
              <li>최근 1~3개월 구간에 최소 30%의 선행 상승이 있어야 합니다.</li>
              <li>최근 20거래일 베이스에서 후반 변동폭이 전반보다 줄고 Higher Low가 형성돼야 합니다.</li>
              <li>10·20일 이동평균선이 상승하고 종가가 베이스 피벗을 돌파해야 BUY입니다.</li>
              <li>손절가는 진입일 저점과 1.5 ADR 위험 한도를 반영하며, WATCH 단계에서는 우측 베이스 저점을 사용합니다.</li>
            </ul>
          </div>

          <div className="track-box track-qullamaggie">
            <h3>🔥 쿨라매기 EP</h3>
            <p className="track-desc">일봉 엔진은 기술적 EP 후보만 탐지합니다. 뉴스 촉매와 장중 Opening Range는 반드시 별도로 확인해야 합니다.</p>
            <ul>
              <li>전일 종가 대비 시가가 10% 이상 갭 상승</li>
              <li>당일 거래량이 직전 20일 평균의 3배 이상이며 전일 고가 위에서 강하게 마감</li>
              <li><strong>WATCH 유지:</strong> 실적·가이던스·중요 뉴스 촉매와 장중 Opening Range High 돌파를 확인하기 전에는 매수하지 않습니다.</li>
              <li><strong>자동매수 주의:</strong> EP를 거래할 때는 위 수동 확인이 끝나기 전 자동매수를 켜지 마십시오.</li>
            </ul>
          </div>

          <div className="principle-box execution-box">
            <h3>⚙️ 자동매매·위험관리 순서</h3>
            <ol>
              <li>신호가 BUY인지 확인합니다. WATCH와 WAIT는 자동매수 대상이 아닙니다.</li>
              <li>가상매매 설정의 <strong>최소 진입 점수</strong>를 통과해야 합니다. 20점 점수는 모멘텀·거래량·50일선 이격·가격 수렴의 보조 지표이며 셋업 자체를 대신하지 않습니다.</li>
              <li>자동매수 ON, 최근 48시간 이내 신호, 잔여 슬롯과 시장 노출 한도를 모두 통과해야 주문됩니다.</li>
              <li>수량은 계좌 위험 예산, 진입가와 손절가의 거리, 사용 가능한 자금 중 가장 보수적인 값으로 정합니다.</li>
              <li>초기 손절가는 셋업 계산값을 우선 사용하고 유효하지 않으면 매수가 대비 5%를 적용합니다.</li>
              <li>설정한 목표 수익률(기본 15%)에 도달하면 절반을 익절하고, 잔여 물량은 이익폭 보존 비율에 따라 추적합니다.</li>
            </ol>
          </div>

          <div className="principle-box discord-box">
            <h3>🔔 Discord 알림</h3>
            <p>스캔 결과나 WATCH 후보는 보내지 않습니다. 가상매매가 실제로 매수·매도 처리된 경우에만 회사명, 체결가, 수량, 전략, 조건, 목표가와 손절가 또는 실현손익을 전송합니다.</p>
          </div>
        </div>
      </div>
    </div>
  );
};

export default TradingPlaybook;

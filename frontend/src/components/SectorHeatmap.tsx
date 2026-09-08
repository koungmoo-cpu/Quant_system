import React, { useEffect } from "react";
import { useStore } from "../store/useStore";
import "./SectorHeatmap.css";

const SectorHeatmap: React.FC = () => {
  const { sectorData, fetchSectorData } = useStore();

  useEffect(() => {
    fetchSectorData();
  }, [fetchSectorData]);

  if (!sectorData || sectorData.length === 0) return null;

  return (
    <section className="sector-heatmap">
      <h3>🔥 S&amp;P 500 Sector Momentum <span>(5D)</span></h3>
      <div className="sector-grid">
        {sectorData.map((s) => {
          const isPositive = s.return_pct >= 0;
          // Calculate opacity based on return magnitude (max roughly at 5%)
          const magnitude = Math.min(Math.abs(s.return_pct) / 5, 1);
          // Base color 10b981 (green) or ef4444 (red) mixed with some opacity
          const bgColor = isPositive 
            ? `rgba(16, 185, 129, ${0.3 + (magnitude * 0.7)})` 
            : `rgba(239, 68, 68, ${0.3 + (magnitude * 0.7)})`;

          // Format name nicely (e.g. "Consumer Discretionary" -> "Cons Discret" or let it wrap)
          // We can let it wrap via CSS
          return (
            <div 
              key={s.ticker}
              className="sector-cell"
              style={{ backgroundColor: bgColor }}
              title={`${s.name} (${s.ticker})\nReturn: ${s.return_pct > 0 ? "+" : ""}${s.return_pct}%\nCurrent: $${s.current}`}
            >
              <span className="sector-name">
                {s.name}
              </span>
              <span className="sector-return">
                {s.return_pct > 0 ? "+" : ""}{s.return_pct.toFixed(2)}%
              </span>
            </div>
          );
        })}
      </div>
    </section>
  );
};

export default SectorHeatmap;

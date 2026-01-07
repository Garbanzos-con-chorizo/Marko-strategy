from dataclasses import dataclass, field
from typing import List, Tuple, Any, Deque
from collections import deque
import numpy as np
import random
import logging

# We assume these imports are available in the execution environment
from live_engine.core.trade_types import TradeIntent
from live_engine.market.types import Bar

@dataclass
class MarkoV4State:
    """
    Serializable state for Marko V4.
    """
    # History Buffers
    closes: Deque[float] = field(default_factory=lambda: deque(maxlen=300))
    returns: Deque[float] = field(default_factory=lambda: deque(maxlen=300))
    sma_buffer: Deque[float] = field(default_factory=lambda: deque(maxlen=300))
    vol_buffer: Deque[float] = field(default_factory=lambda: deque(maxlen=300))
    vol_ema_buffer: Deque[float] = field(default_factory=lambda: deque(maxlen=300))
    
    # Markov State
    P: np.ndarray = field(default_factory=lambda: np.array([0.81, 0.09, 0.09, 0.01], dtype=float))
    phi_star: float = 0.5
    phi_star_prev: float = 0.5
    phi_hist: Deque[float] = field(default_factory=lambda: deque(maxlen=51))
    
    bar_count: int = 0
    
    # Telemetry Snapshots
    last_decision: str = "WAIT"
    active_filters: List[str] = field(default_factory=list)
    conviction_score: float = 0.0
    risk_multiplier: float = 1.0
    
    # Explicit Telemetry Fields (matching metadata.json)
    vol_current: float = 0.0
    vol_ema: float = 0.0
    trend_bullish: bool = False


class MarkoV4Pure:
    """
    Pure Logic Implementation of MARKO V4.
    Compatible with MARKO Strategy Package Contract.
    """
    
    def __init__(self, params: dict):
        self.p = params
        self.logger = logging.getLogger("MARKO.PURE")
        
        # Default Params mapping
        self.sma_period = self.p.get('sma_period', 50)
        self.phi_min = self.p.get('phi_min', 0.02)
        self.phi_max = self.p.get('phi_max', 0.95)
        self.min_risk = self.p.get('min_risk', 0.02)
        self.max_risk = self.p.get('max_risk', 0.12)
        self.risk_shape = self.p.get('risk_shape', 1.5)
        self.vol_window = self.p.get('vol_window', 30)
        self.vol_ema_period = self.p.get('vol_ema_period', 120)
        self.vol_multiplier = self.p.get('vol_multiplier', 1.5)
        self.exit_on_vol_spike = self.p.get('exit_on_vol_spike', False)
        self.min_bars = self.p.get('min_bars', 150)
        self.phi_decay = self.p.get('phi_decay', 0.9)
        self.min_trade_prob = self.p.get('min_trade_prob', 0.15)
        self.bayes_prior_var = self.p.get('bayes_prior_var', 0.002)
        self.bayes_obs_var = self.p.get('bayes_obs_var', 0.004)

    def step(self, bar: Bar, state: MarkoV4State) -> Tuple[List[Any], MarkoV4State]:
        """
        Pure Step Function.
        """
        # Init state if None
        if state is None:
            state = MarkoV4State()
            # Initialize phi from P
            state.phi_star = float(state.P[1] + state.P[3])
            state.phi_star_prev = state.phi_star
            state.phi_hist.append(state.phi_star)

        # Increment bar count
        state.bar_count += 1
        
        # Update Data Buffers
        state.closes.append(bar.close)
        self._update_indicators(bar.close, state)
        
        # Update Snapshot fields
        state.vol_current = state.vol_buffer[-1] if state.vol_buffer else 0.0
        state.vol_ema = state.vol_ema_buffer[-1] if state.vol_ema_buffer else 0.0
        
        actions = []
        
        # Warmup check
        if len(state.closes) < self.sma_period:
            state.last_decision = "WARMUP"
            return actions, state
            
        # 1. Markov Update
        self._update_markov_state(state)
        
        # 2. Volatility Filter
        dyn_thresh = self._get_dynamic_vol_threshold(state)
        high_vol = False
        if dyn_thresh is not None and state.vol_buffer[-1] > dyn_thresh:
            high_vol = True
            if "VOL_SPIKE" not in state.active_filters:
                state.active_filters.append("VOL_SPIKE")
        else:
             if "VOL_SPIKE" in state.active_filters:
                state.active_filters.remove("VOL_SPIKE")

        # 3. Trend Signal
        bullish = state.closes[-1] > state.sma_buffer[-1]
        state.trend_bullish = bullish
        
        # Logic:
        state.last_decision = "WAIT"

        # EXIT LOGIC equivalent
        if not bullish:
            actions.append(TradeIntent(bar.symbol, "SELL", 0.0, bar.timestamp, "MARKO_V4_PURE"))
            state.last_decision = "SELL (Trend)"
            return actions, state
            
        if self.exit_on_vol_spike and high_vol:
            actions.append(TradeIntent(bar.symbol, "SELL", 0.0, bar.timestamp, "MARKO_V4_PURE"))
            state.last_decision = "SELL (Vol)"
            return actions, state

        # ENTRY LOGIC
        if bullish and not high_vol and dyn_thresh is not None:
             p_trade = 1.0 - state.phi_star
             p_trade = max(self.min_trade_prob, min(1.0, p_trade))
             
             if random.random() <= p_trade:
                 # Sizing
                 conv = self._compute_conviction(state)
                 base_risk = self._current_risk_fraction(state)
                 eff_risk = base_risk * conv
                 eff_risk = max(self.min_risk, min(self.max_risk, eff_risk))
                 
                 state.risk_multiplier = base_risk
                 state.conviction_score = conv
                 
                 actions.append(TradeIntent(bar.symbol, "BUY", eff_risk, bar.timestamp, "MARKO_V4_PURE"))
                 state.last_decision = "BUY"
        
        return actions, state

    # --- Helpers (Stateless or State-passing) ---

    def _update_indicators(self, new_close, state):
        # Returns
        if len(state.closes) > 1:
            prev = state.closes[-2]
            ret = (new_close - prev) / prev
            state.returns.append(ret)
        else:
            state.returns.append(0.0)
            
        # SMA
        if len(state.closes) >= self.sma_period:
             sma = np.mean(list(state.closes)[-self.sma_period:])
             state.sma_buffer.append(sma)
        else:
             state.sma_buffer.append(new_close)
             
        # Vol
        if len(state.returns) >= self.vol_window:
             vol = np.std(list(state.returns)[-self.vol_window:])
             state.vol_buffer.append(vol)
        else:
             state.vol_buffer.append(0.0)
             
        # Vol EMA
        val = state.vol_buffer[-1]
        alpha = 2.0 / (self.vol_ema_period + 1.0)
        if len(state.vol_ema_buffer) > 0:
            prev = state.vol_ema_buffer[-1]
            new_ema = alpha * val + (1.0 - alpha) * prev
            state.vol_ema_buffer.append(new_ema)
        else:
            state.vol_ema_buffer.append(val)

    def _build_transition_matrix(self, phi: float) -> np.ndarray:
        b = (0.9 - phi) * 0.1
        c = (0.9 - phi) * 0.9
        d = (0.1 + phi) * 0.9
        e = (0.1 + phi) * 0.1
        vec = [0.81, c, 0.09, b, 0.09, b, 0.81, c, 0.09, d, 0.01, e, 0.01, e, 0.09, d]
        return np.array(vec, dtype=float).reshape((4, 4), order="F")

    def _update_markov_state(self, state: MarkoV4State):
        E = self._build_transition_matrix(state.phi_star)
        state.P = state.P.dot(E)
        total = state.P.sum()
        if total > 0: state.P /= total
        
        raw_phi = float(state.P[1] + state.P[3])
        
        # Bayesian
        K = self.bayes_prior_var / (self.bayes_prior_var + self.bayes_obs_var)
        phi_new = state.phi_star + K * (raw_phi - state.phi_star)
        phi_new = self.phi_decay * state.phi_star + (1.0 - self.phi_decay) * phi_new
        phi_new = max(self.phi_min, min(self.phi_max, phi_new))
        
        state.phi_star_prev = state.phi_star
        state.phi_star = phi_new
        state.phi_hist.append(state.phi_star)

    def _get_dynamic_vol_threshold(self, state):
        if state.bar_count < max(self.min_bars, self.vol_window + self.vol_ema_period):
            return None
        try:
             base = state.vol_ema_buffer[-1]
        except IndexError: return None
        
        if not np.isfinite(base) or base <= 0: return None
        return base * self.vol_multiplier

    def _compute_conviction(self, state):
         # Trend Strength
         if len(state.sma_buffer) < 2: trend = 0.0
         else:
             sma_now = state.sma_buffer[-1]
             sma_prev = state.sma_buffer[-2]
             if sma_prev == 0: trend = 0.0
             else: trend = (sma_now - sma_prev)/abs(sma_prev)
             
         # Stability
         phi_ema = float(np.mean(list(state.phi_hist)))
         phi_stab = abs(state.phi_star - phi_ema)
         vol_stab = abs(state.vol_buffer[-1] - state.vol_ema_buffer[-1])
         
         coop = (1.0 - state.phi_star)
         trend_scaled = np.tanh(trend * 5.0)
         vol_stab_scaled = np.tanh(0.1/(vol_stab+1e-6))
         phi_stab_scaled = np.tanh(0.1/(phi_stab+1e-6))
         
         conv = 0.5*coop + 0.3*trend_scaled + 0.1*vol_stab_scaled + 0.1*phi_stab_scaled
         factor = 0.5 + conv
         
         denom = (self.phi_max - self.phi_min) + 1e-9
         delta_phi = abs(state.phi_star - state.phi_star_prev) / denom
         certainty = 0.5 + 0.5 * (1.0 - min(1.0, delta_phi))
         
         factor *= certainty
         return max(0.3, min(1.8, factor))

    def _current_risk_fraction(self, state) -> float:
        denom = (self.phi_max - self.phi_min) + 1e-12
        phi_norm = (state.phi_star - self.phi_min) / denom
        phi_norm = max(0.0, min(1.0, phi_norm))
        x = phi_norm ** self.risk_shape
        risk = self.max_risk - (self.max_risk - self.min_risk) * x
        return max(self.min_risk, min(self.max_risk, risk))

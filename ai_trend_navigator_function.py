import numpy as np
import pandas as pd
import pandas_ta as ta


# ---------------------------------------------------------------------------
# Logging helper — uses the bot's cprint/console_with_tag if available in the
# calling module's globals; falls back to plain print so the module is safe
# to import standalone or in unit tests.
# ---------------------------------------------------------------------------
def _log(msg: str, tag: str = "INFO") -> None:
    import builtins
    _cprint = getattr(builtins, "_bot_cprint", None)
    if callable(_cprint):
        _cprint(msg, tag)
    else:
        print(f"[{tag}] {msg}")


def consolewithtag(msg: str, tag: str = "INFO") -> None:  # noqa: N802
    _log(msg, tag)


def _calculate_hl2_series(df):
    return (df["high"] + df["low"]) / 2.0



def _calculate_hma_series(series, length):
    if series is None or len(series) < length:
        return pd.Series(index=series.index if series is not None else None, dtype=float)
    return ta.hma(series, length=length)



def _calculate_vwap_series(df):
    required_cols = {"high", "low", "close", "volume"}
    if df is None or df.empty or not required_cols.issubset(df.columns):
        return pd.Series(index=df.index if df is not None else None, dtype=float)
    typical_price = (df["high"] + df["low"] + df["close"]) / 3.0
    cumulative_tpv = (typical_price * df["volume"]).cumsum()
    cumulative_vol = df["volume"].replace(0, np.nan).cumsum()
    return cumulative_tpv / cumulative_vol



def _calculate_price_source_series(df, price_value, ma_len):
    price_value = str(price_value).strip().lower()

    if price_value == "hl2":
        return _calculate_hl2_series(df).rolling(window=ma_len).mean()
    if price_value == "vwap":
        vwap_series = _calculate_vwap_series(df)
        return vwap_series.shift(ma_len)
    if price_value == "sma":
        return df["close"].rolling(window=ma_len).mean()
    if price_value == "wma":
        return ta.wma(df["close"], length=ma_len)
    if price_value == "ema":
        return ta.ema(df["close"], length=ma_len)
    if price_value == "hma":
        return _calculate_hma_series(df["close"], ma_len)

    raise ValueError(f"Unsupported price_value: {price_value}")



def _calculate_target_source_series(df, target_value, ma_len_):
    target_value_key = str(target_value).strip().lower()

    if target_value_key == "price action":
        return ta.rma(df["close"], length=ma_len_)
    if target_value_key == "vwap":
        vwap_series = _calculate_vwap_series(df)
        return vwap_series.shift(ma_len_)
    if target_value_key == "volatility":
        return ta.atr(df["high"], df["low"], df["close"], length=14)
    if target_value_key == "sma":
        return df["close"].rolling(window=ma_len_).mean()
    if target_value_key == "wma":
        return ta.wma(df["close"], length=ma_len_)
    if target_value_key == "ema":
        return ta.ema(df["close"], length=ma_len_)
    if target_value_key == "hma":
        return _calculate_hma_series(df["close"], ma_len_)

    raise ValueError(f"Unsupported target_value: {target_value}")



def _mean_of_k_closest(value_series, target_series, number_of_closest_values, window_size):
    result = np.full(len(value_series), np.nan, dtype=float)
    values = value_series.to_numpy(dtype=float)
    targets = target_series.to_numpy(dtype=float)

    for current_index in range(len(value_series)):
        target_value = targets[current_index]
        if np.isnan(target_value):
            continue

        closest_distances = [1e10] * number_of_closest_values
        closest_values = [0.0] * number_of_closest_values

        max_lookback = min(window_size, current_index)
        if max_lookback < 1:
            continue

        for i in range(1, max_lookback + 1):
            historical_value = values[current_index - i]
            if np.isnan(historical_value):
                continue

            distance = abs(target_value - historical_value)
            max_dist_index = 0
            max_dist_value = closest_distances[0]

            for j in range(1, number_of_closest_values):
                if closest_distances[j] > max_dist_value:
                    max_dist_index = j
                    max_dist_value = closest_distances[j]

            if distance < max_dist_value:
                closest_distances[max_dist_index] = distance
                closest_values[max_dist_index] = historical_value

        result[current_index] = float(sum(closest_values)) / float(number_of_closest_values)

    return pd.Series(result, index=value_series.index, dtype=float)



def _calculate_knn_prediction_series(knn_ma_series, close_series, smoothing_period):
    price_series = (knn_ma_series + close_series) / 2.0
    c_series = ta.rma(knn_ma_series.shift(1), length=smoothing_period)
    o_series = ta.rma(knn_ma_series, length=smoothing_period)

    prediction_raw = np.full(len(price_series), np.nan, dtype=float)
    price_values = price_series.to_numpy(dtype=float)
    c_values = c_series.to_numpy(dtype=float)
    o_values = o_series.to_numpy(dtype=float)

    for current_index in range(len(price_series)):
        current_price = price_values[current_index]
        if np.isnan(current_price):
            continue

        pos_count = 0
        neg_count = 0
        min_distance = 1e11
        nearest_offset = None
        max_lookback = min(10, current_index)

        if max_lookback < 1:
            continue

        for j in range(1, max_lookback + 1):
            historical_price = price_values[current_index - j]
            if np.isnan(historical_price):
                continue

            distance = np.sqrt((historical_price - current_price) ** 2)
            if distance < min_distance:
                min_distance = distance
                nearest_offset = j

                historical_c = c_values[current_index - nearest_offset]
                historical_o = o_values[current_index - nearest_offset]
                if np.isnan(historical_c) or np.isnan(historical_o):
                    continue

                neg = historical_c > historical_o
                pos = historical_c < historical_o

                if pos:
                    pos_count += 1
                if neg:
                    neg_count += 1

        prediction_raw[current_index] = 1.0 if pos_count > neg_count else -1.0

    prediction_raw_series = pd.Series(prediction_raw, index=price_series.index, dtype=float)
    prediction_series = ta.wma(prediction_raw_series, length=3)
    return prediction_raw_series, prediction_series



def _is_crossover(series_a, series_b):
    if len(series_a) < 2 or len(series_b) < 2:
        return False
    current_a = series_a.iloc[-1]
    previous_a = series_a.iloc[-2]
    current_b = series_b.iloc[-1]
    previous_b = series_b.iloc[-2]
    if pd.isna(current_a) or pd.isna(previous_a) or pd.isna(current_b) or pd.isna(previous_b):
        return False
    return previous_a <= previous_b and current_a > current_b



def _is_crossunder(series_a, series_b):
    if len(series_a) < 2 or len(series_b) < 2:
        return False
    current_a = series_a.iloc[-1]
    previous_a = series_a.iloc[-2]
    current_b = series_b.iloc[-1]
    previous_b = series_b.iloc[-2]
    if pd.isna(current_a) or pd.isna(previous_a) or pd.isna(current_b) or pd.isna(previous_b):
        return False
    return previous_a >= previous_b and current_a < current_b



def calculate_ai_trend_navigator(
    df,
    price_value="hl2",
    ma_len=5,
    target_value="Price Action",
    ma_len_=5,
    number_of_closest_values=3,
    smoothing_period=50,
):
    """
    Live-use translation of TradingView 'AI Trend Navigator'.

    Main outputs for strategy use:
      - knn_ma_value: latest plotted classifier line value in price terms
      - knn_ma_color: UP / DOWN / NEUTRAL based on latest line slope

    Expected df columns:
      open, high, low, close, volume
    Expected index:
      DatetimeIndex
    """
    try:
        if df is None or df.empty:
            return None

        required_cols = {"open", "high", "low", "close", "volume"}
        if not required_cols.issubset(df.columns):
            consolewithtag("AI Trend Navigator error: DataFrame missing OHLCV columns", "ERROR")
            return None

        minimum_bars = max(ma_len, ma_len_, smoothing_period, number_of_closest_values, 30) + 15
        if len(df) < minimum_bars:
            return None

        work_df = df.copy().sort_index()
        window_size = max(number_of_closest_values, 30)

        value_in_series = _calculate_price_source_series(work_df, price_value, ma_len)
        target_in_series = _calculate_target_source_series(work_df, target_value, ma_len_)

        knn_ma_series = _mean_of_k_closest(
            value_in_series,
            target_in_series,
            number_of_closest_values,
            window_size,
        )

        knn_ma_plot_series = ta.wma(knn_ma_series, length=5)
        ma_knn_series = ta.rma(knn_ma_series, length=smoothing_period)
        prediction_raw_series, prediction_series = _calculate_knn_prediction_series(
            knn_ma_series,
            work_df["close"],
            smoothing_period,
        )

        if knn_ma_plot_series is None or len(knn_ma_plot_series.dropna()) < 3:
            return None

        latest_knn_ma_value = knn_ma_plot_series.iloc[-1]
        previous_knn_ma_value = knn_ma_plot_series.iloc[-2]
        two_back_knn_ma_value = knn_ma_plot_series.iloc[-3]

        if pd.isna(latest_knn_ma_value) or pd.isna(previous_knn_ma_value):
            return None

        if latest_knn_ma_value > previous_knn_ma_value:
            knn_ma_color = "UP"
        elif latest_knn_ma_value < previous_knn_ma_value:
            knn_ma_color = "DOWN"
        else:
            knn_ma_color = "NEUTRAL"

        latest_prediction = prediction_series.iloc[-1] if prediction_series is not None and len(prediction_series) > 0 else np.nan
        prediction_bias = "POSITIVE" if not pd.isna(latest_prediction) and latest_prediction > 0 else "NEGATIVE"

        switch_up = False
        switch_dn = False
        if not pd.isna(two_back_knn_ma_value):
            switch_up = previous_knn_ma_value < latest_knn_ma_value and previous_knn_ma_value <= two_back_knn_ma_value
            switch_dn = previous_knn_ma_value > latest_knn_ma_value and previous_knn_ma_value >= two_back_knn_ma_value

        cross_over_ma = _is_crossover(knn_ma_plot_series, ma_knn_series)
        cross_under_ma = _is_crossunder(knn_ma_plot_series, ma_knn_series)
        cross_over_close = _is_crossover(knn_ma_plot_series, work_df["close"])
        cross_under_close = _is_crossunder(knn_ma_plot_series, work_df["close"])

        result = {
            "knn_ma_value": round(float(latest_knn_ma_value), 2),
            "knn_ma_color": knn_ma_color,
            "ma_knn_value": round(float(ma_knn_series.iloc[-1]), 2) if ma_knn_series is not None and not pd.isna(ma_knn_series.iloc[-1]) else None,
            "knn_prediction_raw": float(prediction_raw_series.iloc[-1]) if prediction_raw_series is not None and not pd.isna(prediction_raw_series.iloc[-1]) else None,
            "knn_prediction": round(float(latest_prediction), 2) if not pd.isna(latest_prediction) else None,
            "prediction_bias": prediction_bias,
            "cross_over_ma": bool(cross_over_ma),
            "cross_under_ma": bool(cross_under_ma),
            "cross_over_close": bool(cross_over_close),
            "cross_under_close": bool(cross_under_close),
            "switch_up": bool(switch_up),
            "switch_dn": bool(switch_dn),
            "source_price_value": price_value,
            "source_target_value": target_value,
        }

        return result

    except Exception as e:
        consolewithtag(f"AI Trend Navigator calculation error: {e}", "ERROR")
        import traceback
        traceback.print_exc()
        return None

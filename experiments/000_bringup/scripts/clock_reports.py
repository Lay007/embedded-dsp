"""Decode and validate version 2 register and output reports."""

FIELDS = {
    "REGISTERS": (
        "rcc_cr rcc_pllcfgr rcc_cfgr rcc_dckcfgr1 rcc_dckcfgr2 pwr_cr1 pwr_csr1 "
        "flash_acr systick_ctrl systick_load scb_cpacr scb_ccr dwt_ctrl demcr dbgmcu_cr scb_scr"
    ).split(),
    "CLOCK": (
        "source configured_hz system_core_clock sysclk_hz hclk_hz pclk1_hz pclk2_hz sws pllsrc "
        "pllm plln pllp pllq pll_input_hz vco_hz hsirdy pllrdy ahb_div apb1_div apb2_div timpre "
        "vos oden odrdy odswen odswrdy flash_ws systick_core systick_reload usart3_sel usart3_hz"
    ).split(),
    "PWM": (
        "instance channel gpio af mode timer_hz psc arr ccr expected_millihz duty_permille "
        "cr1 ccmr1 ccer dier cnt1 cnt2"
    ).split(),
    "MCO": "enabled divider expected_hz gpio af".split(),
    "HEALTH": "sequence uptime_ms rollover_ok hardfault_active".split(),
}
TEXT_FIELDS = {"board", "mcu", "workload", "source", "instance", "gpio", "mode"}


def decode(registers):
    r = registers
    cfgr, pll = r["rcc_cfgr"], r["rcc_pllcfgr"]
    sws = cfgr >> 2 & 3
    m, n, p, q = pll & 63, pll >> 6 & 511, ((pll >> 16 & 3) + 1) * 2, pll >> 24 & 15
    src = pll >> 22 & 1
    source_hz = 8_000_000 if src else 16_000_000
    vco = source_hz * n // m if m else 0
    sysclk = {0: 16_000_000, 1: 8_000_000, 2: vco // p}.get(sws, 0)
    ahb = 1 << (0, 0, 0, 0, 0, 0, 0, 0, 1, 2, 3, 4, 6, 7, 8, 9)[cfgr >> 4 & 15]
    apb = (1, 1, 1, 1, 2, 4, 8, 16)
    apb1, apb2 = apb[cfgr >> 10 & 7], apb[cfgr >> 13 & 7]
    hclk = sysclk // ahb
    timpre = r["rcc_dckcfgr1"] >> 24 & 1
    timer = hclk if apb1 <= (4 if timpre else 1) else hclk // apb1 * (4 if timpre else 2)
    result = dict(
        source={0: "HSI", 1: "HSE", 2: "PLL"}.get(sws, "INVALID"),
        sysclk_hz=sysclk, hclk_hz=hclk, pclk1_hz=hclk // apb1, pclk2_hz=hclk // apb2,
        sws=sws, pllsrc=src, pllm=m, plln=n, pllp=p, pllq=q,
        pll_input_hz=source_hz // m if m else 0, vco_hz=vco,
        hsirdy=r["rcc_cr"] >> 1 & 1, pllrdy=r["rcc_cr"] >> 25 & 1,
        ahb_div=ahb, apb1_div=apb1, apb2_div=apb2, timpre=timpre,
        vos=r["pwr_cr1"] >> 14 & 3, oden=r["pwr_cr1"] >> 16 & 1,
        odrdy=r["pwr_csr1"] >> 16 & 1, odswen=r["pwr_cr1"] >> 17 & 1,
        odswrdy=r["pwr_csr1"] >> 17 & 1, flash_ws=r["flash_acr"] & 15,
        systick_core=r["systick_ctrl"] >> 2 & 1, systick_reload=r["systick_load"],
        usart3_sel=r["rcc_dckcfgr2"] >> 4 & 3,
    )
    result["usart3_hz"] = (hclk // apb1, sysclk, 16_000_000, 32768)[result["usart3_sel"]]
    return result, timer


def validate_clock_report(report, clock_mhz):
    raw, c, pwm, mco, health = (report[k] for k in FIELDS)
    decoded, timer_hz = decode(raw)
    if any(c[key] != value for key, value in decoded.items()):
        raise ValueError("Register decode disagrees with CLOCK")
    hz = clock_mhz * 1_000_000
    if c["configured_hz"] != hz or c["system_core_clock"] != hz or c["hclk_hz"] != hz:
        raise ValueError("Configured, CMSIS and register-derived clocks disagree")
    if (c["sws"], c["hsirdy"], c["pllrdy"]) != ((0, 1, 0) if clock_mhz == 16 else (2, 1, 1)):
        raise ValueError("Unexpected SYSCLK switch or oscillator readiness")
    if c["pllsrc"] != 0 or raw["rcc_cr"] & (1 << 16):
        raise ValueError("Expected HSI with HSE disabled")
    if clock_mhz == 216:
        if not raw["pwr_csr1"] & (1 << 14):
            raise ValueError("Voltage scaling is not ready")
        required = dict(pllm=16, plln=432, pllp=2, pllq=9, vos=3,
                        oden=1, odrdy=1, odswen=1, odswrdy=1, flash_ws=7)
    else:
        required = dict(oden=0, odswen=0, flash_ws=0)
    required.update(timpre=0, systick_core=1, systick_reload=hz // 1000 - 1, usart3_sel=0)
    if any(c[key] != value for key, value in required.items()) or raw["systick_ctrl"] & 7 != 7:
        raise ValueError("Clock profile register settings failed validation")
    if (raw["scb_cpacr"] >> 20 & 15 != 15 or not raw["dwt_ctrl"] & 1
            or not raw["demcr"] & (1 << 24) or raw["scb_scr"] & 4):
        raise ValueError("Unexpected core debug or sleep state")
    if raw["scb_ccr"] >> 16 & 3 != 0:
        raise ValueError("This measurement profile expects both caches disabled")
    if (pwm["instance"], pwm["channel"], pwm["gpio"], pwm["af"]) != ("TIM2", 1, "PA0", 1):
        raise ValueError("Unexpected PWM output pin")
    if pwm["mode"] not in {"constant", "fixed"}:
        raise ValueError("Unknown PWM mode")
    psc = 15 if pwm["mode"] == "fixed" else timer_hz // 1_000_000 - 1
    if (pwm["timer_hz"], pwm["psc"], pwm["arr"], pwm["ccr"]) != (timer_hz, psc, 999, 500):
        raise ValueError("Unexpected timer dividers")
    if (pwm["expected_millihz"] != timer_hz * 1000 // ((psc + 1) * 1000)
            or pwm["duty_permille"] != 500 or pwm["dier"] != 0
            or pwm["cr1"] != 0x81 or pwm["ccmr1"] != 0x68 or pwm["ccer"] != 1):
        raise ValueError("PWM mode or interrupt configuration failed")
    if not 0 <= pwm["cnt1"] <= 999 or not 0 <= pwm["cnt2"] <= 999:
        raise ValueError("Timer counter outside ARR")
    if mco["enabled"] not in {0, 1} or mco["divider"] != 5:
        raise ValueError("Invalid MCO setting")
    if mco["expected_hz"] != (hz // 5 if mco["enabled"] else 0):
        raise ValueError("MCO frequency mismatch")
    if mco["enabled"] and (raw["rcc_cfgr"] >> 30 != 0 or raw["rcc_cfgr"] >> 27 & 7 != 7):
        raise ValueError("MCO register configuration mismatch")
    if health["rollover_ok"] != 1 or health["hardfault_active"] != 0:
        raise ValueError("Counter rollover test or fault state failed")

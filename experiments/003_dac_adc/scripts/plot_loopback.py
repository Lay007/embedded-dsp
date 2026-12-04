"""Plot accepted measured ADC/FIR data; synthetic MODEL records are rejected."""
import argparse
import hashlib
import json
from pathlib import Path
import struct

from analyze_loopback import ROOT, CONTRACT, analyze, f32


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True, help='Accepted hardware uart.ndjson')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    raw = args.input.read_bytes()
    result = analyze(raw)
    if result['evidence_level'] != 'TARGET':
        raise ValueError('Measured-data figure requires TARGET evidence; MODEL data is not plotted')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import numpy as np

    data = {case['case']: dict(adc=[], output=[]) for case in result['cases']}
    for row in (json.loads(line) for line in raw.splitlines()):
        if row.get('type') == 'chunk':
            data[row['case']]['adc'].extend(f32(v * f32(1 / 4095)) for v in row['adc'])
            data[row['case']]['output'].extend(struct.unpack('<f', struct.pack('<I', int(v, 16)))[0] for v in row['output_hex'])
    contract = json.loads(CONTRACT.read_bytes())
    step = result['cases'][0]
    edge = step['input_edge']
    fig, axes = plt.subplots(2, 1, figsize=(9, 5.8), constrained_layout=True)
    colors = ('#727b83', '#1766a5')
    left, right = edge - 24, edge + 80
    axes[0].step(np.arange(left, right) - edge, data['step']['adc'][left:right], where='post',
                 color=colors[0], linewidth=1.2, label='ADC input')
    axes[0].plot(np.arange(left, right) - edge, data['step']['output'][left:right],
                 color=colors[1], linewidth=1.6, label='MCU FIR output')
    axes[0].axvline(step['delay_samples'], color=colors[1], linestyle=':', linewidth=0.9)
    axes[0].set(xlabel='Samples relative to recorded input step', ylabel='Normalized code',
                title=f"Recorded step response; half-step delay = {step['delay_samples']} samples")
    start, count = contract['analysis_start'], contract['analysis_samples']
    frequencies = np.fft.rfftfreq(count, 1 / contract['sample_rate_hz']) / 1000
    for key, color, label in [('adc', colors[0], 'ADC input'), ('output', colors[1], 'MCU FIR output')]:
        values = np.array(data['two_tone'][key][start:start + count])
        spectrum = abs(np.fft.rfft(values - np.mean(values))) * (2 / count)
        axes[1].plot(frequencies, 20 * np.log10(np.maximum(spectrum, 1e-8)),
                     color=color, linewidth=0.9, label=label)
    axes[1].set(xlim=(0, 24), ylim=(-125, 0), xlabel='Frequency (kHz, nominal sample clock)',
                ylabel='Amplitude (dB, ref = 1.0)', title='Recorded two-tone spectrum; 3072-point coherent DFT')
    for axis in axes:
        axis.grid(True, color='#dddddd', linewidth=0.5)
        axis.legend(loc='best', frameon=False, fontsize=9)
        axis.spines['top'].set_visible(False)
        axis.spines['right'].set_visible(False)
    args.output.mkdir(parents=True, exist_ok=True)
    for suffix in ('png', 'svg'):
        fig.savefig(args.output / ('loopback.' + suffix), dpi=180)
    plt.close(fig)
    try:
        source = args.input.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        source = args.input.name
    provenance = dict(source=source, raw_sha256=hashlib.sha256(raw).hexdigest(),
                      script='experiments/003_dac_adc/scripts/plot_loopback.py',
                      script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                      matplotlib=matplotlib.__version__, numpy=np.__version__,
                      notes='TARGET records only; ADC codes normalized by 4095, no voltage/frequency calibration',
                      files={name: hashlib.sha256((args.output / name).read_bytes()).hexdigest()
                             for name in ('loopback.png', 'loopback.svg')})
    (args.output / 'provenance.json').write_text(json.dumps(provenance, indent=2) + '\n', encoding='utf-8', newline='\n')
    print('Wrote measured step/spectrum figure and provenance')


if __name__ == '__main__':
    main()

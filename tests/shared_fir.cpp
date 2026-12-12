#include "dsp_core/dsp.hpp"
#include "dsp_core/fixed_fir.hpp"
#include <iomanip>
#include <iostream>
#include <limits>

int main() {
    std::size_t taps, count;
    if (!(std::cin >> taps >> count) || !taps || !count || taps > 64 || count > 256) return 1;
    std::vector<std::int16_t> h(taps), x(count);
    std::vector<float> hf, xf;
    for (auto& value : h) {
        if (!(std::cin >> value)) return 1;
        hf.push_back(value / 32768.0f);
    }
    for (auto& value : x) {
        if (!(std::cin >> value)) return 1;
        xf.push_back(value / 32768.0f);
    }
    const auto q = dsp_core::dsp::convolve_q15(x, h);
    const auto f = dsp_core::dsp::convolve_f32(xf, hf);
    if (q.size() != f.size()) return 2;
    std::cout << std::setprecision(std::numeric_limits<float>::max_digits10);
    for (std::size_t i = 0; i < q.size(); ++i) std::cout << q[i] << ' ' << f[i] << '\n';
}

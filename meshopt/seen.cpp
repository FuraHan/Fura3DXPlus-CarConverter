#include <vector>
#include <algorithm>
#include <cstddef>
#ifndef MESHOPTIMIZER_API
#define MESHOPTIMIZER_API extern "C"
#endif
// for reduce.py's unseen(): one side's z-buffer of points: marks the triangles whose points are in front
MESHOPTIMIZER_API void fura_seen(const double* abc, const double* face, const int* n, size_t tris, const double* v, double half, double step, int size, unsigned char* seen)
{
    std::vector<double> front((size_t)(size + 1) * (size + 1), 9e9);
    for (int pass = 0; pass < 2; ++pass)
        for (size_t t = 0; t < tris; ++t) {
            const double *q = abc + 9 * t, *f = face + 3 * t;
            if (!(f[0] * v[0] + f[1] * v[1] + f[2] * v[2] < 0)) continue;
            double c[3][3]; // corners in this view: side, up, depth
            for (int k = 0; k < 3; ++k) for (int a = 0; a < 3; ++a) { const double* w = v + (a == 0 ? 3 : a == 1 ? 6 : 0); c[k][a] = q[3*k]*w[0] + q[3*k+1]*w[1] + q[3*k+2]*w[2]; }
            int k = n[t];
            for (int j = 0; j < k; ++j) for (int i = 0; i + j < k; ++i) {
                double a = (i + 1.0/3) / k, b = (j + 1.0/3) / k, o = 1 - a - b;
                int x = std::clamp((int)((c[0][0]*o + c[1][0]*a + c[2][0]*b + half) / step), 0, size), y = std::clamp((int)((c[0][1]*o + c[1][1]*a + c[2][1]*b + half) / step), 0, size);
                double z = c[0][2]*o + c[1][2]*a + c[2][2]*b, &z0 = front[(size_t)x * (size + 1) + y];
                if (!pass) { if (z < z0) z0 = z; }
                else if (z <= z0) { seen[t] = 1; goto next; }
            }
            next:;
        }
}

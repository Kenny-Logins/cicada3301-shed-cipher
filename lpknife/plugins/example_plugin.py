"""Example plugin. Any .py file in this folder is loaded automatically; add your own steps the same way."""
from lpk.core import step


@step('mirror_pairs', 'order', params={'keep': ('swap', 'swap: exchange each neighbouring pair')})
def mirror_pairs(s, keep):
    """Swap each neighbouring pair of runes (example of a user-added step)."""
    d = list(s.data)
    for i in range(0, len(d) - 1, 2):
        d[i], d[i + 1] = d[i + 1], d[i]
    return s.but(data=d)

import gzip

import pandas as pd

from loadgen.nasa import longest_gap, per_minute


def test_per_minute_counts_fills_gaps_and_reports_bad_lines(tmp_path):
    line = '%s - - [01/Jul/1995:%s -0400] "GET / HTTP/1.0" 200 1\n'
    text = (line % ("a", "00:00:01") + line % ("b", "00:00:59") + line % ("a", "00:04:00") + "alyssa.p")
    path = tmp_path / "log.gz"
    path.write_bytes(gzip.compress(text.encode()))

    s, bad = per_minute(path)

    assert s.tolist() == [2, 0, 0, 0, 1]
    assert s.index[0] == pd.Timestamp("1995-07-01 00:00")
    assert bad == 1
    assert longest_gap(s) == (pd.Timestamp("1995-07-01 00:01"), 3)

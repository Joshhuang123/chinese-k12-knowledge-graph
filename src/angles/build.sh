#!/usr/bin/env bash
# 仅修改实验时需要 React 18、React DOM 18 与 esbuild。成品离线运行。
set -euo pipefail
cd "$(dirname "$0")"
{
    cat base
    echo '/* React, React DOM, Scheduler'
    cat LICENSE-react
    echo '*/'
    esbuild app.jsx --bundle --minify --legal-comments=inline
    echo '</script></body></html>'
} > ../../angles.html

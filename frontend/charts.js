/* Chart specifications are shared with the server-side PDF renderer. */
function renderCharts(charts, rowCount, target, statusTarget) {
  const palette = ['#60a5fa', '#a78bfa', '#34d399', '#fbbf24', '#fb7185', '#22d3ee', '#fb923c', '#e879f9'];
  const format = value => Number(value).toLocaleString('es-SV', {maximumFractionDigits: 2});
  const make = (tag, attrs = {}, text) => {
    const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
    Object.entries(attrs).forEach(([key, value]) => node.setAttribute(key, value));
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const root = target || document.getElementById('charts');
  root.replaceChildren();
  (statusTarget || document.getElementById('chartStatus')).textContent = charts.length
    ? `${charts.length} gráficas seleccionadas según las columnas de ${rowCount} registros. También se incluirán en el PDF.`
    : 'No se detectaron fechas, medidas numéricas o categorías adecuadas para generar gráficas.';
  charts.forEach(chart => {
    const section = document.createElement('section');
    section.className = 'chart';
    const heading = document.createElement('h3');
    heading.textContent = chart.title;
    section.appendChild(heading);
    const scroll = document.createElement('div');
    scroll.className = 'chart-scroll';
    const svg = make('svg', {viewBox: '0 0 600 340', role: 'img', 'aria-label': chart.title});
    svg.style.minWidth = '400px';
    svg.appendChild(make('title', {}, chart.title));
    const append = (tag, attrs, text) => { const n = make(tag, attrs, text); svg.appendChild(n); return n; };
    const label = (x, y, text, anchor = 'start') => append('text', {x, y, fill: '#cbd5e1', 'font-size': 12, 'text-anchor': anchor}, text);
    const tooltip = (node, text) => node.appendChild(make('title', {}, text));
    const short = text => String(text).length > 23 ? `${String(text).slice(0, 22)}…` : text;
    if (chart.type === 'pie') {
      const total = chart.values.reduce((sum, n) => sum + n, 0);
      let angle = -Math.PI / 2;
      chart.values.forEach((value, i) => {
        const next = angle + value / total * Math.PI * 2;
        const color = palette[i % palette.length];
        let shape;
        if (value === total) shape = append('circle', {cx: 145, cy: 155, r: 105, fill: color});
        else shape = append('path', {d: `M 145 155 L ${145 + 105 * Math.cos(angle)} ${155 + 105 * Math.sin(angle)} A 105 105 0 ${next - angle > Math.PI ? 1 : 0} 1 ${145 + 105 * Math.cos(next)} ${155 + 105 * Math.sin(next)} Z`, fill: color});
        tooltip(shape, `${chart.labels[i]}: ${format(value)} (${(value / total * 100).toFixed(1)}%)`);
        append('rect', {x: 275, y: 30 + i * 37, width: 12, height: 12, fill: color});
        label(295, 40 + i * 37, `${short(chart.labels[i])}: ${format(value)} (${(value / total * 100).toFixed(1)}%)`);
        angle = next;
      });
    } else if (chart.type === 'bar' || chart.type === 'histogram') {
      const min = Math.min(0, ...chart.values), max = Math.max(0, ...chart.values);
      const x = value => 180 + (value - min) / (max - min || 1) * 300;
      append('line', {x1: x(0), x2: x(0), y1: 15, y2: 305, stroke: '#64748b'});
      const step = 280 / Math.max(1, chart.values.length);
      chart.values.forEach((value, i) => {
        const y = 20 + i * step;
        const text = label(170, y + 16, short(chart.labels[i]), 'end');
        tooltip(text, chart.labels[i]);
        const rect = append('rect', {x: Math.min(x(0), x(value)), y, width: Math.abs(x(value) - x(0)), height: Math.min(25, step - 5), fill: value < 0 ? '#fb7185' : palette[i % palette.length], rx: 3});
        tooltip(rect, `${chart.labels[i]}: ${format(value)}`);
        label(490, y + 16, format(value));
      });
      label(330, 330, chart.y_label || 'Valor', 'middle');
    } else {
      const points = chart.type === 'scatter' ? chart.points : chart.values.map((v, i) => [i, v]);
      const xs = points.map(p => p[0]), ys = points.map(p => p[1]);
      const xmin = Math.min(...xs), xmax = Math.max(...xs), ymin = Math.min(0, ...ys), ymax = Math.max(0, ...ys);
      const x = v => 75 + (v - xmin) / (xmax - xmin || 1) * 470;
      const y = v => 270 - (v - ymin) / (ymax - ymin || 1) * 225;
      for (let i = 0; i <= 4; i++) {
        const value = ymin + (ymax - ymin) * i / 4;
        append('line', {x1: 75, x2: 545, y1: y(value), y2: y(value), stroke: '#334155'});
        label(65, y(value) + 4, format(value), 'end');
      }
      if (chart.type === 'line') append('polyline', {points: points.map(p => `${x(p[0])},${y(p[1])}`).join(' '), fill: 'none', stroke: palette[0], 'stroke-width': 3});
      points.forEach((p, i) => {
        const point = append('circle', {cx: x(p[0]), cy: y(p[1]), r: 4, fill: palette[chart.type === 'scatter' ? 1 : 0]});
        tooltip(point, chart.type === 'line' ? `${chart.labels[i]}: ${format(p[1])}` : `${chart.x_label}: ${format(p[0])}; ${chart.y_label}: ${format(p[1])}`);
        if (chart.type === 'line' && (i % Math.max(1, Math.ceil(points.length / 5)) === 0 || i === points.length - 1)) label(x(p[0]), 293, chart.labels[i], 'middle');
      });
      if (chart.type === 'scatter') {
        label(75, 293, format(xmin)); label(545, 293, format(xmax), 'end');
      }
      label(310, 330, chart.x_label || '', 'middle');
      label(75, 20, chart.y_label || 'Valor');
    }
    scroll.appendChild(svg);
    section.appendChild(scroll);
    const note = document.createElement('p');
    note.textContent = chart.note || '';
    note.style.color = '#94a3b8';
    section.appendChild(note);
    root.appendChild(section);
  });
}

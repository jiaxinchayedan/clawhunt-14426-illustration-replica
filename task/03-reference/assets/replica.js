/* 山谷驿站夜景 · 参考成品脚本。
 *
 * 页面上的六个图层是 index.html 里的内联 SVG；本脚本只做三件事：
 *   1. 读 src/design-data.js，在插画上生成「叠加设计稿」层（不请求 02-inputs）；
 *   2. 把六个图层开关接到对应 <g> 的 display 上；
 *   3. 鼠标悬停图层时，在右侧面板显示它的 id 与标注取值。
 */
(function () {
  'use strict';

  var SVG_NS = 'http://www.w3.org/2000/svg';
  var data = window.DESIGN_DATA;
  var svg = document.getElementById('replica');
  var overlay = document.getElementById('design-overlay');
  var overlayBox = document.getElementById('toggle-overlay');
  var hint = document.getElementById('ann-hint');
  var values = document.getElementById('ann-values');
  var fieldId = document.getElementById('ann-id');
  var fieldX = document.getElementById('ann-x');
  var fieldY = document.getElementById('ann-y');
  var fieldW = document.getElementById('ann-w');
  var fieldH = document.getElementById('ann-h');
  var fieldFill = document.getElementById('ann-fill');
  var fieldStroke = document.getElementById('ann-stroke');
  var layersById = {};

  if (!data || !svg || !overlay) {
    return;
  }

  // 1. 叠加层：数据只来自 src/design-data.js
  data.layers.forEach(function (layer) {
    var group = document.createElementNS(SVG_NS, 'g');
    group.setAttribute('id', 'design-' + layer.id);
    group.setAttribute('data-layer', layer.id);
    layer.shapes.forEach(function (shape) {
      var el = document.createElementNS(SVG_NS, shape.tag);
      Object.keys(shape.attrs).forEach(function (name) {
        el.setAttribute(name, shape.attrs[name]);
      });
      group.appendChild(el);
    });
    overlay.appendChild(group);
    layersById[layer.id] = layer;
  });

  // 2. 图层显隐
  function applyLayer(box) {
    var group = document.getElementById(box.getAttribute('data-layer'));
    if (group) {
      group.style.display = box.checked ? '' : 'none';
    }
  }

  Array.prototype.forEach.call(
    document.querySelectorAll('.layer-list input[type="checkbox"]'),
    function (box) {
      box.addEventListener('change', function () {
        applyLayer(box);
      });
      applyLayer(box);
    }
  );

  // 3. 叠加设计稿
  function applyOverlay() {
    overlay.style.display = overlayBox.checked ? '' : 'none';
  }

  overlayBox.addEventListener('change', applyOverlay);
  applyOverlay();

  // 4. 悬停标注
  function showAnnotation(id) {
    var layer = id ? layersById[id] : null;
    if (!layer) {
      // 移出插画：取值文本一并清空，DOM 里不再留着图层 id
      fieldId.textContent = '';
      fieldX.textContent = '';
      fieldY.textContent = '';
      fieldW.textContent = '';
      fieldH.textContent = '';
      fieldFill.textContent = '';
      fieldStroke.textContent = '';
      values.hidden = true;
      hint.hidden = false;
      return;
    }
    fieldId.textContent = layer.id;
    fieldX.textContent = 'x ' + layer.bbox.x;
    fieldY.textContent = 'y ' + layer.bbox.y;
    fieldW.textContent = '宽 ' + layer.bbox.width;
    fieldH.textContent = '高 ' + layer.bbox.height;
    fieldFill.textContent = layer.fill;
    fieldStroke.textContent = String(layer.stroke_width);
    hint.hidden = true;
    values.hidden = false;
  }

  svg.addEventListener('mousemove', function (event) {
    var target = event.target;
    var group = target && target.closest ? target.closest('g.layer') : null;
    showAnnotation(group ? group.id : null);
  });

  svg.addEventListener('mouseleave', function () {
    showAnnotation(null);
  });
})();

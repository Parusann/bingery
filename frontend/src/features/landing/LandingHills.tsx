import { useEffect, useRef } from "react";
import vertexSource from "./landing-hills.vert?raw";
import "./landing-hills.css";

const fragmentSource = `
precision mediump float;
varying vec3 vPosition;
void main() {
  float distanceToCenter = length(vPosition);
  vec3 peach = vec3(0.96, 0.71, 0.56);
  vec3 violet = vec3(0.42, 0.28, 0.50);
  vec3 tint = mix(peach, violet, smoothstep(20.0, 100.0, distanceToCenter));
  gl_FragColor = vec4(tint, max((112.0 - distanceToCenter) / 256.0 * 0.85, 0.0));
}`;

function makeTerrain(canvas: HTMLCanvasElement) {
  const gl = canvas.getContext("webgl", { alpha: true, antialias: false });
  if (!gl) return;
  const program = gl.createProgram();
  if (!program) return;
  for (const [type, source] of [[gl.VERTEX_SHADER, vertexSource], [gl.FRAGMENT_SHADER, fragmentSource]] as const) {
    const shader = gl.createShader(type);
    if (!shader) {
      gl.deleteProgram(program);
      return;
    }
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
    gl.deleteShader(shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    gl.deleteProgram(program);
    return;
  }

  const segments = 128;
  const row = segments + 1;
  const vertices = new Float32Array(row * row * 2);
  const indices = new Uint16Array(segments * segments * 6);
  let triangle = 0;
  for (let z = 0; z <= segments; z++) {
    for (let x = 0; x <= segments; x++) {
      const index = z * row + x;
      vertices[index * 2] = (x / segments - 0.5) * 192;
      vertices[index * 2 + 1] = (z / segments - 0.5) * 192;
      if (x < segments && z < segments) {
        const below = index + row;
        indices[triangle++] = index;
        indices[triangle++] = below;
        indices[triangle++] = index + 1;
        indices[triangle++] = below;
        indices[triangle++] = below + 1;
        indices[triangle++] = index + 1;
      }
    }
  }
  const vertexBuffer = gl.createBuffer();
  const indexBuffer = gl.createBuffer();
  const dispose = () => {
    gl.deleteBuffer(vertexBuffer);
    gl.deleteBuffer(indexBuffer);
    gl.deleteProgram(program);
  };
  if (!indexBuffer || !vertexBuffer) {
    dispose();
    return;
  }
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, vertexBuffer);
  gl.bufferData(gl.ARRAY_BUFFER, vertices, gl.STATIC_DRAW);
  const ground = gl.getAttribLocation(program, "ground");
  gl.enableVertexAttribArray(ground);
  gl.vertexAttribPointer(ground, 2, gl.FLOAT, false, 0, 0);
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, indexBuffer);
  gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, indices, gl.STATIC_DRAW);
  gl.enable(gl.CULL_FACE);
  gl.enable(gl.DEPTH_TEST);
  gl.enable(gl.BLEND);
  gl.blendFuncSeparate(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
  const time = gl.getUniformLocation(program, "time");
  const aspect = gl.getUniformLocation(program, "aspect");
  return {
    dispose,
    draw(seconds: number) {
      gl.viewport(0, 0, canvas.width, canvas.height);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      gl.uniform1f(aspect, canvas.width / canvas.height);
      gl.uniform1f(time, seconds * 0.35);
      gl.drawElements(gl.TRIANGLES, indices.length, gl.UNSIGNED_SHORT, 0);
    },
  };
}

export function LandingHills() {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !window.WebGLRenderingContext) return;
    const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
    let terrain: ReturnType<typeof makeTerrain>;
    let frame = 0;
    let seconds = 0;
    let lastDraw = 0;
    let inView = false;
    let unavailable = false;

    const tick = (now: number) => {
      if (!terrain) return;
      if (!lastDraw || now - lastDraw >= 1000 / 30) {
        if (lastDraw) seconds += Math.min((now - lastDraw) / 1000, 0.1);
        terrain.draw(seconds);
        lastDraw = now;
        canvas.dataset.ready = "true";
      }
      frame = requestAnimationFrame(tick);
    };
    const update = () => {
      cancelAnimationFrame(frame);
      lastDraw = 0;
      if (motion.matches) delete canvas.dataset.ready;
      if (motion.matches || !inView || document.hidden || unavailable) return;
      terrain ??= makeTerrain(canvas);
      if (!terrain) {
        unavailable = true;
        return;
      }
      frame = requestAnimationFrame(tick);
    };
    const size = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect;
      const scale = Math.min(1, 1920 / Math.max(width, height, 1));
      canvas.width = Math.max(1, Math.round(width * scale));
      canvas.height = Math.max(1, Math.round(height * scale));
      update();
    });
    const visibility = new IntersectionObserver(([entry]) => {
      inView = entry.isIntersecting;
      update();
    });
    const lost = (event: Event) => {
      event.preventDefault();
      unavailable = true;
      terrain = undefined;
      delete canvas.dataset.ready;
      update();
    };
    const restored = () => {
      unavailable = false;
      update();
    };
    size.observe(canvas);
    visibility.observe(canvas);
    motion.addEventListener("change", update);
    document.addEventListener("visibilitychange", update);
    canvas.addEventListener("webglcontextlost", lost);
    canvas.addEventListener("webglcontextrestored", restored);
    return () => {
      cancelAnimationFrame(frame);
      size.disconnect();
      visibility.disconnect();
      motion.removeEventListener("change", update);
      document.removeEventListener("visibilitychange", update);
      canvas.removeEventListener("webglcontextlost", lost);
      canvas.removeEventListener("webglcontextrestored", restored);
      terrain?.dispose();
      delete canvas.dataset.ready;
    };
  }, []);
  return <div className="landing-hills" aria-hidden="true"><canvas ref={canvasRef} /></div>;
}

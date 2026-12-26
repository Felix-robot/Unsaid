/**
 * WebGL2 felt planets: every planet is a real sphere, textured by the flattened
 * wool sprites (triplanar), lit from a fixed upper-left light.
 * The own planet carries the close-up horizon artwork as its top cap, so the
 * close-up and the star map are the same object at different distances.
 */
export type Mat3 = [
  number,
  number,
  number,
  number,
  number,
  number,
  number,
  number,
  number,
]

export interface PlanetDraw {
  key: string
  /** Row-major view rotation of the planet (view = M * local). */
  m: Mat3
  fog: number
  blur: number
  glow: number
}

const VS = `#version 300 es
in vec2 p;void main(){gl_Position=vec4(p,0.,1.);}`
const FS = `#version 300 es
precision highp float;precision highp int;
uniform sampler2D uT,uH;uniform vec2 uC;uniform float uR,uFog,uBlur,uGlow,uCap,uFlat,uTurn;uniform mat3 uM;uniform float uRidge[65];
out vec4 o;
float h21(vec2 p){p=fract(p*vec2(123.34,345.45));p+=dot(p,p+34.345);return fract(p.x*p.y);}
float vn(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h21(i),h21(i+vec2(1,0)),f.x),mix(h21(i+vec2(0,1)),h21(i+vec2(1,1)),f.x),f.y);}
float ridge(float u){float x=clamp(u,0.,1.)*64.;int i=int(floor(x));return mix(uRidge[i],uRidge[min(64,i+1)],fract(x));}
vec3 tx(vec2 q){return textureLod(uT,.5+q*.412,max(0.,log2(330./(uR*2.))+uBlur)).rgb;}
void main(){
  vec2 q=(gl_FragCoord.xy-uC)/uR;q.y=-q.y;float r=length(q);
  float an=atan(q.y,q.x),fz=(vn(vec2(an*60.,3.))-.5)*.008+(vn(vec2(an*210.,8.))-.5)*.007;
  float aa=max(1.5/uR,.006+uBlur*.03);
  float edge=1.-smoothstep(1.-aa,1.+aa*.6,r+fz*(1.-uFlat));
  if(edge<=.002){o=vec4(0.);return;}
  float rr=min(r,.9995);vec3 n=vec3(q*(rr/max(r,1e-5)),-sqrt(max(0.,1.-rr*rr)));
  vec3 l=uM*n;vec3 w=pow(abs(l),vec3(7.));w/=w.x+w.y+w.z;
  vec3 c=uTurn>1.5?textureLod(uT,vec2(atan(l.x,-l.z)/6.2831853+.5,asin(clamp(l.y,-1.,1.))/3.14159265+.5),max(0.,log2(330./(uR*2.))+uBlur)).rgb:uTurn>.5?tx(l.z<0.?l.xy:vec2(l.y,-l.x))*w.z+tx(l.x<0.?vec2(l.y,l.z):vec2(-l.y,l.z)*.9)*w.x+tx(vec2(-l.z,l.x)*.9)*w.y:tx(l.xy)*w.z+tx(vec2(l.z,l.y))*w.x+tx(l.xz)*w.y;
  float dif=clamp(dot(n,normalize(vec3(-.42,-.62,-.66)))*.62+.42,0.,1.);
  vec3 lit=c*mix(vec3(.40,.44,.62),vec3(1.92,1.80,1.66),dif);
  float rim=pow(1.-abs(n.z),2.6);lit+=c*rim*vec3(.55,.62,.85)*.55+vec3(.10,.12,.18)*rim*.5;
  if(uCap>.5){
    float rl=length(l.xy),ph=atan(l.x,-l.y);float u=ph/.7768+.5;float mu=1.-abs(mod(u,2.)-1.);
    float dep=(1.-rl)*1617.;
    float v=ridge(mu)+(dep+2.)/264.,vm=v>.95?max(1.9-v,.3):v;
    float k=(1.-smoothstep(1.3,1.8,v))*(1.-smoothstep(.75,1.25,abs(ph)))*smoothstep(.55,.92,uFlat);
    if(k>.001){float lod=max(0.,log2(1617./uR));vec4 hc=textureLod(uH,vec2(mu,vm),lod);
      vec3 hcol=hc.a>.02?hc.rgb/max(hc.a,.02):c;
      float up=mix(1.22,1.,uFlat);lit=mix(lit,hcol*up*mix(1.,.55+.75*dif,1.-uFlat),k*hc.a);}
    float g=vn(gl_FragCoord.xy*.55)+vn(gl_FragCoord.xy*.21);lit*=1.+(g-1.)*.10*smoothstep(240.,900.,uR);
  }
  lit=mix(lit,lit*vec3(1.25,1.08,.80)+vec3(.10,.055,.01),uGlow);
  lit=mix(lit,vec3(.098,.122,.205),uFog);
  o=vec4(lit*edge,edge);
}`

const BIG = 1024
const CELL = 512

export class WoolPlanets {
  readonly atlas = document.createElement("canvas")
  readonly own = document.createElement("canvas")
  private a: Prog | null = null
  private b: Prog | null = null
  private gone = false

  constructor(images: Record<string, HTMLImageElement>, ridge: number[]) {
    this.atlas.width = 2048
    this.atlas.height = 2048
    const make = () => {
      this.a = makeProg(this.atlas, images, ridge, true)
    }
    const makeOwn = () => {
      this.b = makeProg(this.own, images, ridge, false)
    }
    make()
    makeOwn()
    /* 切到后台、内存紧张时手机会收走 WebGL：先退回平面贴图，还回来再重建 */
    for (const [c, again] of [
      [this.atlas, make],
      [this.own, makeOwn],
    ] as const) {
      c.addEventListener("webglcontextlost", (e) => {
        e.preventDefault()
        if (c === this.atlas) this.a = null
        else this.b = null
      })
      c.addEventListener("webglcontextrestored", () => {
        if (!this.gone) again()
      })
    }
  }

  get ok() {
    return (
      !!this.a &&
      !!this.b &&
      !this.a.gl.isContextLost() &&
      !this.b.gl.isContextLost()
    )
  }

  begin() {
    const p = this.a
    if (!p) return
    p.gl.viewport(0, 0, 2048, 2048)
    p.gl.disable(p.gl.SCISSOR_TEST)
    p.gl.clear(p.gl.COLOR_BUFFER_BIT)
    p.gl.enable(p.gl.SCISSOR_TEST)
  }

  /** Renders into cell `slot` (0 = large). Returns the source rect; sphere diameter = size / 1.16. */
  cell(slot: number, d: PlanetDraw): [number, number, number] {
    const size = slot === 0 ? BIG : CELL
    const i = slot - 1
    const x =
      slot === 0 ? 0 : i < 4 ? 1024 + (i % 2) * CELL : ((i - 4) % 4) * CELL
    const y =
      slot === 0
        ? 0
        : i < 4
          ? Math.floor(i / 2) * CELL
          : 1024 + Math.floor((i - 4) / 4) * CELL
    const p = this.a
    if (p) {
      const gy = 2048 - y - size
      p.gl.viewport(x, gy, size, size)
      p.gl.scissor(x, gy, size, size)
      p.draw(d, x + size / 2, gy + size / 2, size / 2.32, 0, 0)
    }
    return [x, y, size]
  }

  static readonly SLOTS = 13

  /** Own planet, drawn 1:1 over the whole viewport (device pixels). */
  drawOwn(
    d: PlanetDraw,
    w: number,
    h: number,
    x: number,
    y: number,
    r: number,
    flat: number,
  ) {
    const p = this.b
    if (!p) return
    if (this.own.width !== w || this.own.height !== h) {
      this.own.width = w
      this.own.height = h
    }
    p.gl.viewport(0, 0, w, h)
    p.gl.disable(p.gl.SCISSOR_TEST)
    p.gl.clear(p.gl.COLOR_BUFFER_BIT)
    // 只画星球盖住的那一块
    const m = r * 1.06
    const x0 = Math.max(0, Math.floor(x - m))
    const y0 = Math.max(0, Math.floor(h - y - m))
    const x1 = Math.min(w, Math.ceil(x + m))
    const y1 = Math.min(h, Math.ceil(h - y + m))
    if (x1 <= x0 || y1 <= y0) return
    p.gl.enable(p.gl.SCISSOR_TEST)
    p.gl.scissor(x0, y0, x1 - x0, y1 - y0)
    p.draw(d, x, h - y, r, 1, flat)
  }

  dispose() {
    this.gone = true
    for (const p of [this.a, this.b])
      p?.gl.getExtension("WEBGL_lose_context")?.loseContext()
    this.a = this.b = null
  }
}

interface Prog {
  gl: WebGL2RenderingContext
  draw: (
    d: PlanetDraw,
    cx: number,
    cy: number,
    r: number,
    cap: number,
    flat: number,
  ) => void
}

function makeProg(
  canvas: HTMLCanvasElement,
  images: Record<string, HTMLImageElement>,
  ridge: number[],
  all: boolean,
): Prog | null {
  const ctx = canvas.getContext("webgl2", {
    alpha: true,
    premultipliedAlpha: true,
    antialias: false,
    preserveDrawingBuffer: true,
  })
  if (!ctx || ctx.isContextLost()) return null
  const gl: WebGL2RenderingContext = ctx
  const pr = gl.createProgram()
  if (!pr) return null
  for (const [type, src] of [
    [gl.VERTEX_SHADER, VS],
    [gl.FRAGMENT_SHADER, FS],
  ] as const) {
    const s = gl.createShader(type)
    if (!s) return null
    gl.shaderSource(s, src)
    gl.compileShader(s)
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) {
      console.error(gl.getShaderInfoLog(s))
      return null
    }
    gl.attachShader(pr, s)
  }
  gl.linkProgram(pr)
  if (!gl.getProgramParameter(pr, gl.LINK_STATUS)) return null
  // biome-ignore lint/correctness/useHookAtTopLevel: a WebGL call, not a hook
  gl.useProgram(pr)
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer())
  gl.bufferData(
    gl.ARRAY_BUFFER,
    new Float32Array([-1, -1, 3, -1, -1, 3]),
    gl.STATIC_DRAW,
  )
  const loc = gl.getAttribLocation(pr, "p")
  gl.enableVertexAttribArray(loc)
  gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0)
  const u = (n: string) => gl.getUniformLocation(pr, n)
  const U = {
    c: u("uC"),
    r: u("uR"),
    fog: u("uFog"),
    blur: u("uBlur"),
    glow: u("uGlow"),
    cap: u("uCap"),
    flat: u("uFlat"),
    turn: u("uTurn"),
    m: u("uM"),
  }
  gl.uniform1i(u("uT"), 0)
  gl.uniform1i(u("uH"), 1)
  gl.uniform1fv(u("uRidge"), new Float32Array(ridge))
  gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true)
  const tex: Record<string, WebGLTexture> = {}
  for (const [k, im] of Object.entries(images)) {
    if (
      !(
        k.startsWith("horizon_") ||
        (k.startsWith("flat_") && (all || k === "flat_own" || k === "flat_mom"))
      )
    )
      continue
    const t = gl.createTexture()
    if (!t) continue
    gl.activeTexture(gl.TEXTURE0)
    gl.bindTexture(gl.TEXTURE_2D, t)
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, im)
    gl.generateMipmap(gl.TEXTURE_2D)
    gl.texParameteri(
      gl.TEXTURE_2D,
      gl.TEXTURE_MIN_FILTER,
      gl.LINEAR_MIPMAP_LINEAR,
    )
    gl.texParameteri(
      gl.TEXTURE_2D,
      gl.TEXTURE_WRAP_S,
      k === "flat_own" ? gl.REPEAT : gl.CLAMP_TO_EDGE,
    )
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE)
    tex[k] = t
  }
  gl.clearColor(0, 0, 0, 0)
  return {
    gl,
    draw(d, cx, cy, r, cap, flat) {
      gl.activeTexture(gl.TEXTURE1)
      gl.bindTexture(
        gl.TEXTURE_2D,
        (d.key === "flat_mom" && tex.horizon_mom) ||
          tex.horizon_closeup ||
          null,
      )
      gl.activeTexture(gl.TEXTURE0)
      gl.bindTexture(gl.TEXTURE_2D, tex[d.key] || tex.flat_own || null)
      gl.uniform2f(U.c, cx, cy)
      gl.uniform1f(U.r, r)
      gl.uniform1f(U.fog, d.fog)
      gl.uniform1f(U.blur, d.blur)
      gl.uniform1f(U.glow, d.glow)
      gl.uniform1f(U.cap, cap)
      gl.uniform1f(U.flat, flat)
      // 竖条纹的两颗接得上，不用转；别的转个角度，免得左右对称像一张脸
      gl.uniform1f(
        U.turn,
        d.key === "flat_aqing" || d.key === "flat_ahe"
          ? 0
          : d.key === "flat_own"
            ? 2
            : 1,
      )
      // 列主序传入行主序矩阵 = 转置 = 逆旋转
      gl.uniformMatrix3fv(U.m, false, d.m)
      gl.drawArrays(gl.TRIANGLES, 0, 3)
    },
  }
}

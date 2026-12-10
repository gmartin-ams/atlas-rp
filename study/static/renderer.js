// Geometry, palette and display-noise LCG follow the original simulator renderers.
// One CSS aperture size is held constant; DPR only changes the backing resolution.
export class Renderer {
  constructor(canvas, payload) {
    this.canvas=canvas; this.ctx=canvas.getContext('2d'); this.p=payload;
    this.tile=document.createElement('canvas'); this.tile.width=payload.display.noise_width;
    this.tile.height=payload.display.noise_height; this.tc=this.tile.getContext('2d');
    const css=payload.aperture_css_px, n=Math.round(css*window.devicePixelRatio);
    canvas.width=n; canvas.height=n; canvas.style.width=`${css}px`;canvas.style.height=`${css}px`;
    this.noiseFrames=0;this.lastFrame=-1;this.shutter();
  }
  shutter(fixation=false) {
    const c=this.ctx,n=this.canvas.width;c.globalAlpha=1;c.fillStyle='#0d1929';c.fillRect(0,0,n,n);
    if(fixation){c.strokeStyle='#8495a6';c.lineWidth=window.devicePixelRatio;c.beginPath();
      c.moveTo(n/2-8,n/2);c.lineTo(n/2+8,n/2);c.moveTo(n/2,n/2-8);c.lineTo(n/2,n/2+8);c.stroke();}
  }
  draw(elapsed) {
    const p=this.p,c=this.ctx,n=this.canvas.width,d=p.display,t=p.settings;
    this.shutter();c.save();c.beginPath();c.arc(n/2,n/2,n/2-2,0,2*Math.PI);c.clip();
    c.fillStyle=d.background_color;c.fillRect(0,0,n,n);c.save();
    c.translate(n/2,n/2);const scale=t.display_size_scale??1;c.scale(n/t.aperture_diameter_mm*scale,n/t.aperture_diameter_mm*scale);
    c.globalAlpha=p.opacity;c.fillStyle=d.target_color;
    if(p.test==='mrtd'&&!p.blank){
      if(p.orientation==='horizontal')c.rotate(Math.PI/2);
      const w=p.size*25.4;for(let i=0;i<4;i++)c.fillRect(-3.5*w+2*i*w,-3.5*w,w,7*w);
    }else if(p.test==='tod'){
      // Positive phase Y is upward, matching ATLAS model coordinates.
      c.translate(p.phase[0]*p.size*t.phase_height_fraction,-p.phase[1]*p.size*t.phase_height_fraction);
      c.rotate(({up:0,right:90,down:180,left:270}[p.orientation])*Math.PI/180);
      c.beginPath();for(let i=0;i<3;i++){const angle=i*2*Math.PI/3,r=2*p.size/3;
        const x=r*Math.sin(angle),y=-r*Math.cos(angle);i?c.lineTo(x,y):c.moveTo(x,y);}
      c.closePath();c.fill();
    }c.restore();
    const frame=Math.floor(elapsed/1000*d.noise_rate_hz);
    if(frame!==this.lastFrame){
      const im=this.tc.createImageData(this.tile.width,this.tile.height);
      let state=(p.noise_seed+Math.imul(frame,0x9e3779b9))>>>0;
      for(let i=0;i<im.data.length;i+=4){state=(Math.imul(1664525,state)+1013904223)>>>0;
        const offset=(state>>>24)-128,light=offset>=0;
        im.data[i]=im.data[i+1]=im.data[i+2]=light?255:0;
        im.data[i+3]=Math.min(255,Math.round(255*Math.abs(offset)/128*(d.noise_pct/100)/(light?1-d.background_luminance:d.background_luminance)));
      }this.tc.putImageData(im,0,0);this.lastFrame=frame;this.noiseFrames++;
    }c.imageSmoothingEnabled=false;c.drawImage(this.tile,0,0,n,n);c.restore();
  }
}

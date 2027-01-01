package cn.sunrain.music;

import android.graphics.*;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.StateListDrawable;

/** Xibao palette and original, resolution-independent artwork. */
final class Skin {
    static final int BG=0xff090f18, PANEL=0xff131e2b, SOFT=0xff1c2b3a, MINT=0xff7ce9cd,
            INK=0xff07231f, TEXT=0xfff4f8fc, DIM=0xffa5b5c7, ERR=0xffffaf9f, AMBER=0xffffbd6b;

    // Overlay, not a replacement background: the playing row keeps its mint mark.
    static StateListDrawable remoteFocus(android.view.View view,boolean action) {
        float density=view.getResources().getDisplayMetrics().density;
        GradientDrawable ring=new GradientDrawable();
        ring.setStroke(Math.max(2,Math.round(2.5f*density)),0xffffd493);
        ring.setColor(0x22ffc573);
        ring.setCornerRadius(11*density);
        StateListDrawable state=new StateListDrawable();
        state.addState(new int[]{action?android.R.attr.state_activated:android.R.attr.state_focused},ring);
        state.addState(new int[0],new android.graphics.drawable.ColorDrawable(0));
        return state;
    }
    static void remoteControl(android.view.View view) {
        view.setDefaultFocusHighlightEnabled(false);
        view.setForeground(remoteFocus(view,false));
    }

    /** Low-contrast light behind the sleeve. Recompute the shader only when bounds change. */
    static final class Backdrop extends Drawable {
        private final Paint light=new Paint();
        private final int color;
        private final boolean split;
        Backdrop(int color,boolean split) { this.color=color; this.split=split; }
        @Override protected void onBoundsChange(Rect b) {
            if (b.isEmpty()) return;
            light.setShader(new RadialGradient(b.left+b.width()*(split?.24f:.48f),b.top+b.height()*.22f,
                    Math.max(b.width(),b.height())*.76f,new int[]{color,0xff14202f,BG},
                    new float[]{0,.57f,1},Shader.TileMode.CLAMP));
        }
        @Override public void draw(Canvas canvas) { canvas.drawRect(getBounds(),light); }
        @Override public void setAlpha(int value) { light.setAlpha(value); }
        @Override public void setColorFilter(ColorFilter value) { light.setColorFilter(value); }
        @Override public int getOpacity() { return PixelFormat.OPAQUE; }
    }

    /** A single code point keeps artist rows distinct from album artwork. */
    static final class Monogram extends Drawable {
        private final String text;
        private final int fill;
        private final Paint pen=new Paint(Paint.ANTI_ALIAS_FLAG);
        Monogram(String name) {
            text=name.substring(0,name.offsetByCodePoints(0,1)).toUpperCase(java.util.Locale.ROOT);
            fill=Color.HSVToColor(new float[]{Math.floorMod(name.hashCode(),360),0.55f,0.39f});
            pen.setTextAlign(Paint.Align.CENTER);
            pen.setTypeface(Typeface.DEFAULT_BOLD);
        }
        @Override public void draw(Canvas c) {
            Rect r=getBounds();
            float size=Math.min(r.width(),r.height());
            pen.setColor(fill);
            c.drawCircle(r.exactCenterX(),r.exactCenterY(),size*.49f,pen);
            pen.setColor(0xffedfff7);
            pen.setTextSize(size*.46f);
            c.drawText(text,r.exactCenterX(),r.exactCenterY()-(pen.descent()+pen.ascent())/2f,pen);
        }
        @Override public void setAlpha(int alpha) { pen.setAlpha(alpha); }
        @Override public void setColorFilter(ColorFilter value) { pen.setColorFilter(value); }
        @Override public int getOpacity() { return PixelFormat.TRANSLUCENT; }
    }
    static GradientDrawable surface(int a, int b, int radius, int border) {
        GradientDrawable d=new GradientDrawable(GradientDrawable.Orientation.TL_BR,new int[]{a,b});
        d.setCornerRadius(radius);
        if (border!=0) d.setStroke(1,border);
        return d;
    }
    static StateListDrawable field(int radius) {
        StateListDrawable d=new StateListDrawable();
        d.addState(new int[]{android.R.attr.state_focused},surface(0xff102c39,0xff112435,radius,MINT));
        d.addState(new int[0],surface(0xff122838,PANEL,radius,0xff2b4150));
        return d;
    }

    /** The login mark sits between the two banks of an abstract, still sea. */
    static final class Horizon extends Drawable {
        private final Paint paint=new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Path wave=new Path();
        @Override public void draw(Canvas canvas) {
            Rect b=getBounds();
            if (b.isEmpty()) return;
            canvas.save();
            canvas.translate(b.exactCenterX(),b.exactCenterY());
            float scale=Math.min(b.width()/228f,b.height()/126f);
            canvas.scale(scale,scale);
            float half=b.width()/(2*scale);
            paint.setStyle(Paint.Style.FILL);
            paint.setAlpha(255);
            paint.setShader(new RadialGradient(0,0,94,new int[]{0xff20434a,0x1518434e,0},null,Shader.TileMode.CLAMP));
            canvas.drawRect(-half,-63,half,63,paint);
            paint.setShader(null);
            paint.setStyle(Paint.Style.STROKE);
            paint.setStrokeWidth(.75f);
            paint.setColor(0x4472e4cf);
            canvas.drawCircle(0,0,47,paint);
            paint.setColor(0x2372e4cf);
            canvas.drawCircle(0,0,59,paint);
            for(int i=0;i<2;i++) {
                canvas.save();
                if (i==1) canvas.scale(-1,1);
                paint.setAlpha(255);
                paint.setShader(new LinearGradient(41,0,half,0,new int[]{0,0x5272e4cf,0},null,Shader.TileMode.CLAMP));
                for(int k=0;k<7;k++) {
                    wave.rewind();
                    wave.moveTo(40,4+k);
                    wave.cubicTo(half*.57f,11+k*3,half*.62f,-25+k*2,half,-7+4*k);
                    canvas.drawPath(wave,paint);
                }
                paint.setShader(null);
                canvas.restore();
            }
            paint.setStyle(Paint.Style.FILL);
            paint.setColor(AMBER);
            canvas.drawCircle(-49,-33,1.7f,paint);
            canvas.drawCircle(77,24,1.2f,paint);
            paint.setColor(0xaa72e4cf);
            canvas.drawCircle(48,-36,1,paint);
            canvas.drawCircle(-73,29,1.2f,paint);
            canvas.restore();
        }
        @Override public void setAlpha(int value) { paint.setAlpha(value); }
        @Override public void setColorFilter(ColorFilter value) { paint.setColorFilter(value); }
        @Override public int getOpacity() { return PixelFormat.TRANSLUCENT; }
    }

    /** Stable landscape for a track without a cover. No remote illustration requests. */
    static final class Landscape extends Drawable {
        private static final int[][] COLORS={
            {0xff122745,0xff46a6ad,0xff347584,0xff1e485c,0xff102e48},
            {0xff27284d,0xffc17e91,0xff8c577d,0xff503d66,0xff262844},
            {0xff1d344a,0xffe2a371,0xff986868,0xff51445b,0xff213146},
            {0xff07364b,0xff6bbda5,0xff427f79,0xff12525d,0xff102c45}
        };
        private final Paint paint=new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Path bank=new Path();
        private final int[] colors;
        private final float sunX,sunY;
        private final Shader sky;
        Landscape(String seed) {
            int index=seed.hashCode()&0x7fffffff;
            colors=COLORS[index%COLORS.length];
            sunX=23+(index>>>5)%54;
            sunY=32+(index>>>14)%11;
            sky=new LinearGradient(0,0,0,68,colors[0],colors[1],Shader.TileMode.CLAMP);
        }
        @Override public void draw(Canvas canvas) {
            Rect r=getBounds();
            if (r.isEmpty()) return;
            canvas.save();
            canvas.translate(r.left,r.top);
            canvas.scale(r.width()/100f,r.height()/100f);
            paint.setStyle(Paint.Style.FILL);
            paint.setShader(sky);
            canvas.drawRect(0,0,100,100,paint);
            paint.setShader(null);
            paint.setColor(0xffffd799);
            canvas.drawCircle(sunX,sunY,12,paint);
            paint.setColor(0xabfff4cd);
            for(int i=1;i<=14;i++) canvas.drawCircle((i*37)%100,(i*17)%27+3,i%4==0?.46f:.22f,paint);
            for(int i=0;i<3;i++){
                int y=44+i*14;
                float crest=(i==1?76:30)+(sunX-50)/3f;
                bank.rewind();
                bank.moveTo(0,y);
                bank.cubicTo(crest, y-10,crest+3,y+29,100,y+6);
                bank.lineTo(100,100);
                bank.lineTo(0,100);
                bank.close();
                paint.setColor(colors[2+i]);
                canvas.drawPath(bank,paint);
                canvas.translate(100,0);
                canvas.scale(-1,1);
            }
            canvas.restore();
        }
        @Override public void setAlpha(int value) { paint.setAlpha(value); }
        @Override public void setColorFilter(ColorFilter value) { paint.setColorFilter(value); }
        @Override public int getOpacity() { return PixelFormat.OPAQUE; }
    }
}

package br.com.kyara.studio3;

import android.content.Context;
import android.content.res.AssetFileDescriptor;
import android.graphics.SurfaceTexture;
import android.media.MediaPlayer;
import android.view.Surface;
import android.view.TextureView;

final class StudioVideo extends TextureView implements TextureView.SurfaceTextureListener {
    private final String asset;
    private final boolean repeat;
    private MediaPlayer player;
    private Surface surface;

    StudioVideo(Context context, String asset, boolean repeat) {
        super(context);
        this.asset = asset;
        this.repeat = repeat;
        setContentDescription("Vídeo da Kiara");
        setSurfaceTextureListener(this);
    }

    @Override public void onSurfaceTextureAvailable(SurfaceTexture texture, int width, int height) {
        release();
        try (AssetFileDescriptor file = getContext().getAssets().openFd(asset)) {
            surface = new Surface(texture);
            player = new MediaPlayer();
            player.setSurface(surface);
            player.setDataSource(file.getFileDescriptor(), file.getStartOffset(), file.getLength());
            player.setVolume(0, 0);
            player.setLooping(repeat);
            player.setOnPreparedListener(prepared -> {
                if (prepared != player) return;
                float mediaRatio = (float) prepared.getVideoWidth() / Math.max(1, prepared.getVideoHeight());
                float viewRatio = (float) getWidth() / Math.max(1, getHeight());
                android.graphics.Matrix fit = new android.graphics.Matrix();
                fit.setScale(Math.min(1, mediaRatio / viewRatio), Math.min(1, viewRatio / mediaRatio),
                        getWidth() / 2f, getHeight() / 2f);
                setTransform(fit);
                prepared.start();
            });
            player.setOnErrorListener((failed, what, extra) -> { release(); setVisibility(GONE); return true; });
            player.prepareAsync();
        } catch (Exception error) {
            release();
            setVisibility(GONE);
        }
    }

    @Override public void onSurfaceTextureSizeChanged(SurfaceTexture surface, int width, int height) {}
    @Override public void onSurfaceTextureUpdated(SurfaceTexture surface) {}
    @Override public boolean onSurfaceTextureDestroyed(SurfaceTexture texture) { release(); return true; }
    @Override protected void onDetachedFromWindow() { release(); super.onDetachedFromWindow(); }

    private void release() {
        if (player != null) { player.release(); player = null; }
        if (surface != null) { surface.release(); surface = null; }
    }
}

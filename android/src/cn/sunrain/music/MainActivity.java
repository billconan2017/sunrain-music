package cn.sunrain.music;

import android.app.*;
import android.content.*;
import android.content.res.ColorStateList;
import android.graphics.*;
import android.graphics.drawable.*;
import android.media.AudioManager;
import android.net.Uri;
import android.os.*;
import android.text.*;
import android.util.LruCache;
import android.view.*;
import android.view.inputmethod.*;
import android.widget.*;
import java.util.*;
import java.util.concurrent.*;
import static android.view.View.*;
import static cn.sunrain.music.Skin.*;
import static cn.sunrain.music.Words.s;
import static cn.sunrain.music.Words.count;
import static android.view.ViewGroup.LayoutParams.*;
import static cn.sunrain.music.Library.Item;
import static cn.sunrain.music.Library.Section;

/** Single-activity UI. The playback service owns the queue across configuration changes. */
public final class MainActivity extends Activity {
    static final int FILL=MATCH_PARENT, WRAP=WRAP_CONTENT;
    private final Handler ui = new Handler(Looper.getMainLooper());
    private final ExecutorService requests = Executors.newFixedThreadPool(3);
    private static final ExecutorService revocations=Executors.newSingleThreadExecutor();
    private static void flushLogouts(Context app) {
        revocations.execute(() -> {
            for (Map.Entry<String,String> row:Vault.pendingLogouts(app).entrySet()) {
                try {
                    Library.logout(row.getValue(),row.getKey());
                    Vault.finishLogout(app,row.getKey());
                } catch (Exception retryLater) {
                    if (Library.expired(retryLater)) Vault.finishLogout(app,row.getKey());
                }
            }
        });
    }
    private static void forgetDevice(Context app,Library previous) {
        String handle=previous.deviceToken();
        if (handle==null) return;
        if (Vault.queueLogout(app,previous.base,handle)) flushLogouts(app);
        else {
            String base=previous.base;
            revocations.execute(() -> {
                try { Library.logout(base,handle); } catch (Exception unavailable) { /* Device storage unavailable. */ }
            });
        }
    }
    private final ExecutorService images = Executors.newFixedThreadPool(2,work -> new Thread(() -> {
        android.os.Process.setThreadPriority(android.os.Process.THREAD_PRIORITY_BACKGROUND);
        work.run();
    },"music-covers"));
    private final Set<String> pendingArt=new HashSet<>();
    private final LruCache<String,Long> failedArt=new LruCache<>(128);
    private final Set<String> itemIds=new HashSet<>();
    private Library.BrowseRequest browseRequest;
    private final ExecutorService pickers=Executors.newSingleThreadExecutor();
    private ChoicePanel<?> chooser;
    private List<Library.Genre> cachedGenres;
    private long genresUntil;
    private String mineView="favorites",mineName="";
    private int mineList;
    private boolean legacyLikes;
    private boolean flinging;
    private long coversDue;
    private Item displayedSong;
    private final LruCache<String,Bitmap> cache = new LruCache<String,Bitmap>(8*1024*1024) {
        @Override protected int sizeOf(String key,Bitmap value) { return value.getByteCount(); }
    };
    private final ArrayList<Item> items = new ArrayList<>();
    private PlaybackService music;
    private boolean tv;
    private View signupBack;
    private final TvPolicy playback=new TvPolicy();
    private final TvPolicy.Horizontal horizontal=new TvPolicy.Horizontal();
    private boolean enterPage;
    private volatile Library api;
    private boolean bound, opened, lyricMode, dragging, active;
    private int pageId, nextOffset;
    private volatile int lyricId;
    private boolean loading, hasMore, showStudio, resuming;
    private final Set<String> updating=new HashSet<>();
    private int resumeTicket;
    private long studioOpened;
    private ImageButton playerHeart,playList;
    private ImageButton videoButton;
    private TextView resumeCard, orderLabel, nextSong;
    private Exception pageFailure;
    private Library.Bookmark resumeAfterLogin;
    private String resumeServer="",resumeUser="";
    private Lyrics lyricText;
    private boolean lyricFailed;
    private Item lyricFor;
    private String query="", genreId="", genreName="";
    private String artistId="",artistName="",artistSearch="";
    private String artistInitial="";
    private static final String[] GROUPS={"solo","band","ensemble","all"};
    private static final int[] GROUP_LABELS={R.string.artists_solo,R.string.artists_band,
            R.string.artists_group,R.string.all_items};
    private static final String[] ORDERS={"popular","name","count"};
    private static final int[] ORDER_LABELS={R.string.artist_popular,R.string.artist_name,R.string.artist_total};
    private static final String[] MV_LANGS={"","zh","en","other","unknown"};
    private static final int[] MV_LABELS={R.string.all_items,R.string.mv_chinese,R.string.mv_english,
            R.string.mv_other,R.string.mv_unknown};
    private int groupIndex,sortIndex,mvIndex;
    private LinearLayout directoryBar;
    private TextView initialButton;
    private TextView artistChip;
    private VideoPlayer video;
    private Dialog authorization;
    private final VideoSession videoSession=new VideoSession();
    private TextView genreButton,earlier,later,offsetButton;
    private boolean splitPlayer;
    private ImageView smallArt;
    private FrameLayout sideStage;
    private LinearLayout queuePreview;
    private ListView previewList;
    private Dialog queueSheet;
    private QueueRows previewRows,sheetRows;
    private LinearLayout lyricPanel,lyricTools;
    private int lyricDelay;
    private final Set<String> reporting=new HashSet<>();
    private Section section=Section.TRACKS;
    private FrameLayout root, artworkBox;
    private LinearLayout home, player, mini, tabs;
    private TextView hint, footer, miniTitle, miniArtist, songTitle, songArtist, details, elapsed, total, queue,
            credits;
    private ImageButton lyricButton, repeat;
    private LyricPane lyrics;
    private ImageButton miniToggle, bigToggle, clearSearch;
    private ProgressBar miniProgress;
    private ImageView miniArt, bigArt;
    private SeekBar timeline;
    private Bitmap tintedCover;
    private EditText search;
    private ListView list;
    private Rows rows;
    private int tvRowHeight;
    private View miniOpen;
    private ImageButton menuButton;
    private Row actionRow;
    private TextView remoteHint;

    private final ServiceConnection binding = new ServiceConnection() {
        @Override public void onServiceConnected(ComponentName name, IBinder service) {
            music = ((PlaybackService.Local)service).get();
            music.onChange = MainActivity.this::refresh;
            if (tv && !active && !isChangingConfigurations() && music.current!=null) music.end();
            if (music.library != null) { library(music.library); return; }
            requests.execute(() -> {
                Library saved = Vault.load(getApplicationContext());
                String host=saved==null?Vault.lastServer(getApplicationContext()):saved.base;
                post(() -> {
                    if (music == null) return;
                    if (music.library!=null) library(music.library);
                    else if (saved == null) showLogin(host,"",true); else library(saved);
                });
            });
        }
        @Override public void onServiceDisconnected(ComponentName name) {
            music = null;
            api = null;
            waiting(s(R.string.reconnect));
        }
    };
    private void post(Runnable action) {
        ui.post(() -> { if (!isDestroyed() && !isFinishing()) action.run(); });
    }
    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        tv=TvMode.enabled(this);
        Words.load(this);
        setTitle(s(R.string.app_name));
        setVolumeControlStream(AudioManager.STREAM_MUSIC);
        root = new FrameLayout(this);
        root.setBackgroundColor(BG);
        // Versions before 0.2 also kept the last server URL outside the encrypted session.
        getSharedPreferences("server",0).edit().clear().apply();
        if (Build.VERSION.SDK_INT >= 30) {
            getWindow().setDecorFitsSystemWindows(false);
            root.setOnApplyWindowInsetsListener((v,insets) -> {
                Insets safe = insets.getInsets(WindowInsets.Type.systemBars()|WindowInsets.Type.displayCutout()|WindowInsets.Type.ime());
                v.setPadding(safe.left,safe.top,safe.right,safe.bottom);
                return insets;
            });
        }
        setContentView(root);
        if (Build.VERSION.SDK_INT>=33) getOnBackInvokedDispatcher().registerOnBackInvokedCallback(0,this::back);
        if (saved != null) {
            try { section = Section.valueOf(saved.getString("section","TRACKS")); }
            catch (IllegalArgumentException oldTab) { section=Section.TRACKS; }
            query = saved.getString("query","");
            genreId=saved.getString("genreId","");
            genreName=saved.getString("genreName","");
            mineList=saved.getInt("mineList",0);
            mineName=saved.getString("mineName","");
            String personal=saved.getString("mineView","");
            if ("recent".equals(personal) || ("list".equals(personal) && mineList>0)) mineView=personal;
            artistId=saved.getString("artistId","");
            artistName=saved.getString("artistName","");
            artistSearch=saved.getString("artistSearch","");
            artistInitial=saved.getString("artistInitial","");
            groupIndex=restoreIndex(saved,"group",GROUPS);
            sortIndex=restoreIndex(saved,"sort",ORDERS);
            mvIndex=restoreIndex(saved,"mvLang",MV_LANGS);
            opened = saved.getBoolean("open");
            lyricMode = saved.getBoolean("lyrics");
        }
        waiting(s(R.string.opening));
        bound = bindService(new Intent(this,PlaybackService.class),binding,BIND_AUTO_CREATE);
        if (!bound) waiting(s(R.string.player_start_failed));
    }
    private static int restoreIndex(Bundle saved,String key,String[] ids) {
        return Math.max(0,Arrays.asList(ids).indexOf(saved.getString(key,"")));
    }
    @Override protected void onSaveInstanceState(Bundle out) {
        out.putString("group",GROUPS[groupIndex]);
        out.putString("sort",ORDERS[sortIndex]);
        out.putString("mvLang",MV_LANGS[mvIndex]);
        super.onSaveInstanceState(out);
        out.putString("section",section.name());
        out.putString("query",query);
        out.putString("genreId",genreId);
        out.putString("genreName",genreName);
        out.putString("mineView",mineView);
        out.putInt("mineList",mineList);
        out.putString("mineName",mineName);
        out.putString("artistId",artistId);
        out.putString("artistName",artistName);
        out.putString("artistSearch",artistSearch);
        out.putString("artistInitial",artistInitial);

        out.putBoolean("open",opened);
        out.putBoolean("lyrics",lyricMode);
    }
    @Override public void onStart() {
        super.onStart();
        flushLogouts(getApplicationContext());
        active = true;
        if (tv && home!=null) refresh();
        scheduleCovers();
        clock.run();
    }
    @Override public void onStop() {
        active = false;
        if (chooser!=null) chooser.close();
        ui.removeCallbacks(loadCovers);
        coversDue=0;
        if (tv && !isChangingConfigurations()) leaveTelevision();
        ui.removeCallbacks(clock);
        super.onStop();
    }
    // Opening a dialog, the soft keyboard or a video isn't leaving the Activity.
    // End on a real exit/stop; leave the phone and automotive session alone.
    private void leaveTelevision() {
        enterPage=false;
        playback.cancel();
        resumeTicket++;
        resuming=false;
        videoSession.pause();
        ui.removeCallbacks(typeAhead);
        if (queueSheet!=null) queueSheet.dismiss();
        if (video!=null) video.dismiss();
        if (music!=null && music.current!=null) music.end();
    }
    @Override public void onResume() {
        super.onResume();
        videoSession.resume();
    }
    @Override public void onPause() {
        // Parked activity: close even when still visible underneath a system restriction.
        videoSession.pause();
        if (video!=null) video.dismiss();
        super.onPause();
    }
    @Override public void onDestroy() {
        if (chooser!=null) chooser.close();
        pickers.shutdownNow();
        if (browseRequest!=null) browseRequest.cancel();
        if (queueSheet!=null) queueSheet.dismiss();
        if (authorization!=null) authorization.dismiss();
        if (music != null) music.onChange = null;
        if (bound) unbindService(binding);
        ui.removeCallbacksAndMessages(null);
        requests.shutdownNow();
        images.shutdownNow();
        super.onDestroy();
    }
    @Override public void onBackPressed() { back(); }
    @Override public boolean dispatchKeyEvent(KeyEvent event) {
        // A full lap can land on the original tab. Don't let an old reply
        // take focus just because that tab happens to be focused again.
        if (tv && event.getAction()==KeyEvent.ACTION_DOWN) {
            int code=event.getKeyCode();
            if (code==KeyEvent.KEYCODE_DPAD_LEFT || code==KeyEvent.KEYCODE_DPAD_RIGHT ||
                    code==KeyEvent.KEYCODE_DPAD_UP || code==KeyEvent.KEYCODE_DPAD_DOWN) {
                enterPage=false;
                if (section==Section.RANDOM && loading) playback.cancel();
            }
        }
        return super.dispatchKeyEvent(event);
    }
    @Override public boolean onKeyDown(int code,KeyEvent key) {
        if (tv && code==KeyEvent.KEYCODE_MENU && api!=null && music!=null && !opened && menuButton!=null) {
            if (key.getRepeatCount()==0) menu(menuButton);
            return true;
        }
        return super.onKeyDown(code,key);
    }
    private void back() {
        if (api==null && signupBack!=null && signupBack.isEnabled()) signupBack.performClick();
        else if (opened && api!=null) expand(false);
        else if (actionRow!=null) setAction(null);
        else if (tv && api!=null && search!=null && search.hasFocus()) {
            keyboardOff();
            focusSongs();
        }
        else if (api!=null && !query.isEmpty()) select(section,"");
        else if (api!=null && !artistId.isEmpty()) select(Section.ARTISTS,artistSearch);
        else if (!tv && api!=null && section!=Section.TRACKS) select(Section.TRACKS,"");
        else {
            if (tv) leaveTelevision();
            finish();
        }
    }

    // Small layout helpers. All sizes except sp text use density-independent pixels.
    private int dp(int n) { return Math.round(n*getResources().getDisplayMetrics().density); }
    private LinearLayout box(boolean horizontal) {
        LinearLayout b = new LinearLayout(this);
        b.setOrientation(horizontal?LinearLayout.HORIZONTAL:LinearLayout.VERTICAL);
        b.setGravity(Gravity.CENTER_VERTICAL);
        return b;
    }
    private int dim(int n) { return n<0?n:dp(n); }
    private <T extends View> T put(LinearLayout parent,T child,int width,int height,float weight) {
        parent.addView(child,new LinearLayout.LayoutParams(dim(width),dim(height),weight));
        return child;
    }
    private <T extends View> T put(LinearLayout parent,T child,int width,int height) {
        return put(parent,child,width,height,0);
    }
    private void pad(View v,int x,int y) { v.setPadding(dp(x),dp(y),dp(x),dp(y)); }
    private void gap(LinearLayout parent,int h) { put(parent,new Space(this),FILL,h); }
    private GradientDrawable shape(int color,int radius) {
        GradientDrawable d = new GradientDrawable();
        d.setColor(color);
        d.setCornerRadius(dp(radius));
        return d;
    }
    private void accent(View v,int radius) {
        v.setBackground(new RippleDrawable(ColorStateList.valueOf(0x42ffffff),
                surface(0xff91efda,0xff63d9c9,dp(radius),0),shape(Color.WHITE,radius)));
    }
    private Drawable glyph(int resource,int tint,int side) {
        Drawable d=getDrawable(resource).mutate();
        d.setTint(tint);
        d.setBounds(0,0,dp(side),dp(side));
        return d;
    }
    private void lead(TextView v,int resource,int color,int size) {
        v.setCompoundDrawablesRelative(glyph(resource,color,size),null,null,null);
        v.setCompoundDrawablePadding(dp(8));
    }
    private void center(TextView t) { t.setGravity(Gravity.CENTER); }
    private void paint(View v,int color,int radius) {
        v.setBackground(new RippleDrawable(ColorStateList.valueOf(0x32ffffff),shape(color,radius),shape(Color.WHITE,radius)));
    }
    private TextView text(String s,int size,int color,boolean bold) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextColor(color);
        t.setTextSize(size);
        t.setGravity(Gravity.CENTER_VERTICAL);
        if (bold) t.setTypeface(Typeface.DEFAULT_BOLD);
        return t;
    }
    private TextView line(String s,int size,int color,boolean bold) {
        TextView t = text(s,size,color,bold);
        t.setSingleLine(true);
        t.setEllipsize(TextUtils.TruncateAt.END);
        return t;
    }
    private TextView button(String title, Runnable click) {
        TextView t = line(title,14,MINT,true);
        t.setGravity(Gravity.CENTER);
        paint(t,PANEL,18);
        pad(t,8,0);
        t.setFocusable(true);
        if (tv) remoteControl(t);
        t.setOnClickListener(v -> click.run());
        return t;
    }
    private ImageButton icon(int id,String title,Runnable click) {
        ImageButton v = new ImageButton(this);
        v.setImageResource(id);
        v.setColorFilter(TEXT);
        v.setContentDescription(title);
        v.setScaleType(ImageView.ScaleType.FIT_CENTER);
        paint(v,Color.TRANSPARENT,40);
        pad(v,9,9);
        v.setFocusable(true);
        if (tv) remoteControl(v);
        v.setOnClickListener(ignore -> click.run());
        return v;
    }
    private ImageView art(int radius) {
        ImageView v = new ImageView(this);
        v.setBackground(shape(SOFT,radius));
        v.setClipToOutline(true);
        v.setScaleType(ImageView.ScaleType.CENTER_CROP);
        v.setImageResource(R.drawable.logo);
        return v;
    }
    private EditText entry(String hintText,int type) {
        EditText e = new EditText(this);
        e.setSingleLine(true);
        e.setInputType(type);
        e.setHint(hintText);
        e.setHintTextColor(DIM);
        e.setTextSize(15);
        e.setTextColor(TEXT);
        e.setBackground(field(dp(15)));
        pad(e,15,0);
        e.setContentDescription(hintText);
        if (tv) remoteControl(e);
        e.setImeOptions(EditorInfo.IME_ACTION_NEXT);
        return e;
    }
    private void keyboardOff() {
        getSystemService(InputMethodManager.class).hideSoftInputFromWindow(root.getWindowToken(),0);
    }
    private void waiting(String s) {
        root.removeAllViews();
        TextView v = text(s,16,DIM,false);
        v.setGravity(Gravity.CENTER);
        root.addView(v);
    }
    private void toast(String s) { Toast.makeText(this,s,Toast.LENGTH_SHORT).show(); }
    private String problem(Exception e) {
        if (e instanceof Library.Error) return Words.describe((Library.Error)e);
        if (e instanceof org.json.JSONException) return s(R.string.bad_response);
        return s(R.string.unreachable);
    }
    private TextView languageButton(boolean compact,Runnable change) {
        TextView t=button(s(compact?R.string.language_compact:R.string.language_picker),change);
        t.setContentDescription(s(R.string.language));
        t.setTextColor(MINT);
        paint(t,compact?0x10162735:PANEL,15);
        pad(t,compact?4:8,0);
        t.setAutoSizeTextTypeUniformWithConfiguration(11,14,1,android.util.TypedValue.COMPLEX_UNIT_SP);
        return t;
    }
    private void toggleLanguage() {
        keyboardOff();
        Words.toggle(this);
        setTitle(s(R.string.app_name));
    }
    private void switchLibraryLanguage() {
        rebuildLibrary(true);
    }
    @Override public void onConfigurationChanged(android.content.res.Configuration config) {
        super.onConfigurationChanged(config);
        // An orientation change is not an exit. Keep the same playback service
        // and video window. Refresh only the responsive activity controls.
        if (video!=null) video.onConfigurationChanged();
        if (root!=null) root.requestApplyInsets();
        if (home!=null && list!=null && search!=null) rebuildLibrary(false);
    }
    private void rebuildLibrary(boolean language) {
        if (api==null || music==null) return;
        String draft=search.getText().toString();
        int cursor=search.getSelectionStart();
        boolean typing=search.hasFocus();
        int first=list.getFirstVisiblePosition();
        int top=list.getChildCount()==0?0:list.getChildAt(0).getTop();
        int lyricOffset=lyrics.getScrollY();
        boolean timing=lyricTools.isShown();
        dragging=false;
        if (language) toggleLanguage();
        // Keep the service, the selected tab, loaded pages and any in-flight requests.
        library(api,true);
        search.setText(draft);
        search.setSelection(cursor>=0?Math.min(cursor,search.length()):search.length());
        if (typing && !opened && !tv && video==null) search.requestFocus();
        if (language) music.refreshLanguage();
        if (!items.isEmpty() && first>=0) list.setSelectionFromTop(first,top);
        if (lyricMode && opened) {
            if (timing) lyricTools.setVisibility(VISIBLE);
            LyricPane pane=lyrics;
            pane.post(() -> {
                if (pane!=lyrics || !opened || !lyricMode) return;
                if (lyricText!=null && lyricText.synced()) progress();
                else pane.scrollTo(0,lyricOffset);
            });
        }
    }
    private void showLogin(String host,String account,boolean keep) {
        CarBrowserService.setEnabled(this,false);
        section=Section.TRACKS;
        query="";
        login(host,account,"",keep,false,false);
    }
    private void login(String address,String account,CharSequence draft,boolean keep,boolean signup,boolean sent) {
        signupBack=null;
        opened = lyricMode = false;
        cachedGenres=null;
        mineView="favorites";
        mineList=0;
        mineName="";
        legacyLikes=false;
        genreId=genreName="";
        artistId=artistName=artistSearch=artistInitial="";
        groupIndex=sortIndex=mvIndex=0;
        reporting.clear();
        lyricDelay=0;
        root.removeAllViews();
        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        scroll.setVerticalScrollBarEnabled(false);
        scroll.setBackground(new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,
                new int[]{0xff0c2230,BG,BG}));
        root.addView(scroll);
        LinearLayout column = box(false);
        int inset=Math.max(dp(23),(getResources().getDisplayMetrics().widthPixels-dp(456))/2);
        column.setPadding(inset,dp(16),inset,dp(24));
        scroll.addView(column);
        FrameLayout head=put(column,new FrameLayout(this),FILL,signup?76:124);
        head.setBackground(new Horizon());
        ImageView logo = new ImageView(this);
        logo.setImageResource(R.drawable.logo);
        int logoSize=dp(signup?62:92);
        head.addView(logo,new FrameLayout.LayoutParams(logoSize,logoSize,Gravity.CENTER));
        center(put(column,text(s(R.string.app_name),30,TEXT,true),FILL,WRAP));
        gap(column,4);
        center(put(column,text(s(signup?R.string.signup:sent?R.string.request_sent:R.string.welcome),15,sent?MINT:DIM,false),FILL,WRAP));
        gap(column,22);
        put(column,text(s(R.string.server),13,MINT,true),FILL,27);
        EditText host = put(column,entry(s(R.string.server_hint),InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_URI),FILL,54);
        host.setContentDescription(s(R.string.server_label));
        host.setImportantForAutofill(IMPORTANT_FOR_AUTOFILL_NO);
        host.setSaveEnabled(false);
        lead(host,R.drawable.server,DIM,19);
        host.setText(address);
        gap(column,12);
        put(column,text(s(R.string.account),13,MINT,true),FILL,27);
        EditText name = put(column,entry(s(R.string.username),InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS),FILL,54);
        name.setAutofillHints(AUTOFILL_HINT_USERNAME);
        name.setText(account);
        lead(name,R.drawable.person,DIM,19);
        gap(column,12);
        FrameLayout passwordRow=put(column,new FrameLayout(this),FILL,54);
        EditText password = entry(s(signup?R.string.set_password:R.string.password),InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD);
        passwordRow.addView(password);
        password.setPadding(dp(15),0,dp(54),0);
        lead(password,R.drawable.lock,DIM,19);
        password.setAutofillHints(signup?"newPassword":AUTOFILL_HINT_PASSWORD);
        password.setSaveEnabled(false);
        password.setText(draft);
        password.setImeOptions((signup?EditorInfo.IME_ACTION_NEXT:EditorInfo.IME_ACTION_DONE)|EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING);
        ImageButton reveal = icon(R.drawable.eye,s(R.string.show_password),() -> {});
        passwordRow.addView(reveal,new FrameLayout.LayoutParams(dp(50),dp(50),Gravity.END|Gravity.CENTER_VERTICAL));
        reveal.setColorFilter(DIM);
        pad(reveal,14,14);
        reveal.setOnClickListener(v -> {
            boolean show=!reveal.isSelected();
            reveal.setSelected(show);
            int cursor=password.getSelectionStart();
            password.setTransformationMethod(show?null:android.text.method.PasswordTransformationMethod.getInstance());
            password.setSelection(cursor<0?password.length():Math.min(password.length(),cursor));
            reveal.setImageResource(show?R.drawable.eye_off:R.drawable.eye);
            reveal.setContentDescription(show?s(R.string.hide_password):s(R.string.show_password));
        });
        EditText confirm=entry(s(R.string.confirm_password),InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD);
        if (signup) {
            gap(column,12);
            put(column,confirm,FILL,54);
            lead(confirm,R.drawable.lock,DIM,19);
            confirm.setSaveEnabled(false);
            confirm.setAutofillHints("newPassword");
            confirm.setImeOptions(EditorInfo.IME_ACTION_DONE|EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING);
            gap(column,10);
            put(column,text(s(R.string.signup_hint),13,DIM,false),FILL,WRAP);
            gap(column,12);
        }
        CheckBox remember=put(column,new CheckBox(this),FILL,48);
        if (signup) remember.setVisibility(GONE);
        if (tv) remoteControl(remember);
        remember.setChecked(keep);
        remember.setText(" "+s(R.string.remember));
        TextView language=languageButton(false,() -> {
            toggleLanguage();
            if (music!=null) music.refreshLanguage();
            login(host.getText().toString(),name.getText().toString(),signup?"":new StringBuilder(password.getText()),remember.isChecked(),signup,sent);
            password.getText().clear();
            confirm.getText().clear();
        });
        head.addView(language,new FrameLayout.LayoutParams(dp(85),dp(44),Gravity.END|Gravity.TOP));
        remember.setTextSize(14);
        remember.setTextColor(DIM);
        TextView message = put(column,text("",13,ERR,false),FILL,WRAP);
        message.setVisibility(GONE);
        message.setAccessibilityLiveRegion(ACCESSIBILITY_LIVE_REGION_POLITE);
        message.setPadding(0,0,0,dp(10));
        int action=signup?R.string.submit_signup:R.string.sign_in;
        TextView submit = put(column,line(s(action),16,INK,true),FILL,54);
        center(submit);
        accent(submit,17);
        submit.setFocusable(true);
        if (tv) remoteControl(submit);
        gap(column,10);
        TextView toggle=put(column,button(s(signup?R.string.return_login:R.string.signup),() -> {
            keyboardOff();
            password.getText().clear();
            confirm.getText().clear();
            login(host.getText().toString(),name.getText().toString(),"",remember.isChecked(),!signup,false);
        }),FILL,48);
        if (signup) signupBack=toggle;
        View[] controls={host,name,password,reveal,confirm,remember,submit,toggle,language};
        submit.setOnClickListener(v -> {
            if (!submit.isEnabled()) return;
            keyboardOff();
            String base = host.getText().toString().trim(), user = name.getText().toString().trim();
            String secret = password.getText().toString();
            if (reveal.isSelected()) reveal.performClick();
            message.setVisibility(GONE);
            if (signup && !secret.contentEquals(confirm.getText())) {
                message.setText(s(R.string.request_mismatch));
                message.setVisibility(VISIBLE);
                confirm.requestFocus();
                return;
            }
            for (View field:controls) field.setEnabled(false);
            boolean rememberDevice=remember.isChecked();
            submit.setText(s(R.string.connecting));
            requests.execute(() -> {
                try {
                    if (signup) {
                        Library.register(base,user,secret);
                        post(() -> {
                            if (signupBack!=toggle || !scroll.isAttachedToWindow()) return;
                            password.getText().clear();
                            confirm.getText().clear();
                            login(base,user,"",remember.isChecked(),false,true);
                        });
                        return;
                    }
                    Library loggedIn = Library.login(base,user,secret,rememberDevice);
                    ui.post(() -> {
                        if (isDestroyed() || isFinishing() || music==null || api!=null || !scroll.isAttachedToWindow()) {
                            forgetDevice(getApplicationContext(),loggedIn);
                            return;
                        }
                        password.setText("");
                        if (loggedIn.base.equals(resumeServer) && loggedIn.user.equals(resumeUser))
                            loggedIn.bookmark=resumeAfterLogin;
                        resumeAfterLogin=null;
                        resumeServer=resumeUser="";
                        Vault.rememberServer(this,loggedIn.base);
                        if (rememberDevice) {
                            try {
                                Vault.save(this,loggedIn);
                                if (loggedIn.bookmark!=null) Vault.remember(this,loggedIn,loggedIn.bookmark);
                            }
                            catch (Exception e) { Vault.clear(this); toast(s(R.string.no_storage)); }
                        } else Vault.clear(this);
                        flushLogouts(getApplicationContext());
                        library(loggedIn);
                    });
                } catch (Exception ex) {
                    post(() -> {
                        if (!scroll.isAttachedToWindow()) return;
                        message.setText(problem(ex));
                        message.setVisibility(VISIBLE);
                        submit.setText(s(action));
                        for (View field:controls) field.setEnabled(true);
                        if (tv) submit.requestFocus();
                    });
                }
            });
        });
        (signup?confirm:password).setOnEditorActionListener((v,id,event) -> { submit.performClick(); return true; });
        gap(column,16);
        TextView note = put(column,text("",13,DIM,false),FILL,WRAP);
        note.setLineSpacing(dp(3),1);
        center(note);
        host.addTextChangedListener(new OnTextChange() {
            @Override public void afterTextChanged(Editable value) { securityNote(note,value.toString()); }
        });
        securityNote(note,host.getText().toString());
        if (tv) {
            View[] order=signup?new View[]{language,host,name,password,confirm,submit,toggle}
                               :new View[]{language,host,name,password,remember,submit,toggle};
            for (View field:order) field.setId(View.generateViewId());
            for (int i=1;i<order.length;i++) {
                order[i-1].setNextFocusDownId(order[i].getId());
                order[i].setNextFocusUpId(order[i-1].getId());
            }
            reveal.setNextFocusUpId(name.getId());
            reveal.setNextFocusDownId(order[4].getId());
            (address.trim().isEmpty()?host:account.trim().isEmpty()?name:password).requestFocus();
        } else if (!signup && !sent && !account.isEmpty() && draft.length()==0) password.requestFocus();
    }
    private void securityNote(TextView note,String address) {
        boolean http=address.trim().toLowerCase(Locale.ROOT).startsWith("http://");
        note.setTextColor(http?AMBER:DIM);
        note.setText(http?s(R.string.http_warning):s(R.string.https_hint));
    }
    private abstract static class OnTextChange implements TextWatcher {
        @Override public void beforeTextChanged(CharSequence s,int start,int count,int after) {}
        @Override public void onTextChanged(CharSequence s,int start,int before,int count) {}
    }
    private void logout() {
        new AlertDialog.Builder(this).setTitle(s(R.string.logout_title)).setMessage(s(R.string.logout_note))
                .setNegativeButton(s(R.string.cancel),null)
                .setPositiveButton(s(R.string.logout),(d,i) -> returnToLogin(false)).show();
    }
    private void returnToLogin(boolean expired) {
        Library previous=api;
        if (previous==null || music==null) return;
        pageId++; lyricId++; resumeTicket++;
        ui.removeCallbacks(typeAhead);
        playback.cancel();
        enterPage=loading=hasMore=false;
        if (browseRequest!=null) browseRequest.cancel();
        if (chooser!=null) chooser.close();
        if (queueSheet!=null) queueSheet.dismiss();
        if (authorization!=null) authorization.dismiss();
        if (video!=null) video.dismiss();
        setAction(null);
        api=null;
        forgetDevice(getApplicationContext(),previous);
        previous.close();
        music.end();
        music.setLibrary(null);
        music.repeat=false;
        // A rejected session must never be reloaded. Keep only a transient
        // resume hint, and only restore it after the same account signs in.
        resumeAfterLogin=expired?previous.bookmark:null;
        resumeServer=expired?previous.base:"";
        resumeUser=expired?previous.user:"";
        Vault.clear(this);
        cache.evictAll();
        pendingArt.clear();
        failedArt.evictAll();
        itemIds.clear();
        MediaCache.get(this).clear();
        updating.clear();
        showStudio=resuming=false;
        lyricFor=null;
        lyricFailed=false;
        pageFailure=null;
        lyricText=null;
        items.clear();
        home=player=null;
        tintedCover=null;
        showLogin(previous.base,expired?previous.user:"",previous.storageId!=null);
    }
    private static String formatBytes(long size) {
        return size>=1024*RangeStore.MIB?String.format(Locale.ROOT,"%.1f GiB",size/(1024.0*RangeStore.MIB)):
                String.format(Locale.ROOT,"%.1f MiB",size/(double)RangeStore.MIB);
    }
    private void cacheSettings() {
        MediaCache disk=MediaCache.get(this);
        ScrollView scroll=new ScrollView(this);
        LinearLayout panel=box(false);
        scroll.addView(panel);
        pad(panel,20,12);
        TextView info=put(panel,text(s(R.string.cache_note),14,DIM,false),FILL,WRAP);
        info.setLineSpacing(dp(3),1);
        for (RangeStore store:new RangeStore[]{disk.audio,disk.video}) {
            gap(panel,16);
            String title=s(store==disk.audio?R.string.cache_audio:R.string.cache_video);
            put(panel,line(title,16,TEXT,true),FILL,32);
            TextView usage=put(panel,line(s(R.string.loading),14,DIM,false),FILL,32);
            LinearLayout actions=put(panel,box(true),FILL,48);
            TextView limit=put(actions,button(s(R.string.cache_limit),() -> {}),0,FILL,1);
            put(actions,new Space(this),10,1);
            TextView clear=put(actions,button(s(R.string.cache_clear),() -> {}),0,FILL,1);
            Runnable update=() -> {
                long used=store.used(),budget=store.limit();
                String amount=formatBytes(used)+"  /  "+(budget==0?s(R.string.cache_off):formatBytes(budget));
                post(() -> { usage.setText(amount); clear.setEnabled(used>0); clear.setAlpha(used>0?1f:.5f); });
            };
            disk.maintenance.execute(update);
            clear.setOnClickListener(v -> {
                clear.setEnabled(false);
                disk.maintenance.execute(() -> { store.clear(); update.run(); });
            });
            limit.setOnClickListener(v -> {
                int[] choices={0,128,256,512,1024,2048,4096};
                int selected=0;
                String[] labels=new String[choices.length];
                for (int i=0;i<choices.length;i++) {
                    long bytes=choices[i]*RangeStore.MIB;
                    if (store.limit()==bytes) selected=i;
                    labels[i]=i==0?s(R.string.cache_off):formatBytes(bytes);
                }
                new AlertDialog.Builder(this).setTitle(title).setSingleChoiceItems(labels,selected,(d,n) -> {
                    d.dismiss();
                    disk.maintenance.execute(() -> { disk.resize(store,choices[n]); update.run(); });
                }).setNegativeButton(s(R.string.cancel),null).show();
            });
        }
        new AlertDialog.Builder(this).setTitle(s(R.string.cache_title)).setView(scroll)
                .setPositiveButton(s(R.string.close),null).show();
    }
    private void renew(Runnable after) {
        Library server=api;
        if (!active || server==null || authorization!=null) return;
        if (server.nativeAccess()) { after.run(); return; }
        EditText secret=entry(s(R.string.password),InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD);
        secret.setSaveEnabled(false);
        secret.setAutofillHints(AUTOFILL_HINT_PASSWORD);
        LinearLayout fields=box(false);
        pad(fields,22,10);
        put(fields,secret,FILL,54);
        TextView note=put(fields,text("",13,DIM,false),FILL,WRAP);
        securityNote(note,server.base);
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle(s(R.string.renew))
                .setMessage(server.user+"  ·  "+server.base).setView(fields)
                .setNegativeButton(s(R.string.cancel),null).setPositiveButton(s(R.string.sign_in),null).create();
        authorization=dialog;
        dialog.setOnDismissListener(d -> { secret.getText().clear(); authorization=null; });
        dialog.show();
        Button ok=dialog.getButton(AlertDialog.BUTTON_POSITIVE);
        ok.setOnClickListener(v -> {
            if (api!=server || !ok.isEnabled()) return;
            String password=secret.getText().toString();
            secret.setEnabled(false);
            ok.setEnabled(false);
            requests.execute(() -> {
                try {
                    Library fresh=Library.login(server.base,server.user,password,server.storageId!=null);
                    ui.post(() -> {
                        if (isDestroyed() || isFinishing() || api!=server || !dialog.isShowing()) {
                            forgetDevice(getApplicationContext(),fresh);
                            return;
                        }
                        try { server.acceptVerification(fresh); }
                        catch (Library.Error invalid) {
                            forgetDevice(getApplicationContext(),fresh);
                            note.setTextColor(ERR);
                            note.setText(problem(invalid));
                            secret.setEnabled(true);
                            ok.setEnabled(true);
                            return;
                        }
                        if (server.storageId!=null) try {
                            Vault.save(this,server);
                            Vault.remember(this,server,server.bookmark);
                        } catch (Exception ignored) { Vault.clear(this); toast(s(R.string.no_storage)); }
                        dialog.dismiss();
                        updateGenre();
                        if (music!=null && music.browser!=null) music.browser.refresh();
                        after.run();
                    });
                } catch(Exception error) {
                    post(() -> {
                        if (api!=server || !dialog.isShowing()) return;
                        note.setTextColor(ERR);
                        note.setText(problem(error));
                        secret.setEnabled(true);
                        ok.setEnabled(true);
                    });
                }
            });
        });
    }
    private void matchVideo(Item song) {
        Library server=api;
        if (server==null || music==null || music.current!=song) return;
        int ticket=videoSession.request();
        if (ticket==0) return;
        Runnable retry=() -> {
            if (videoSession.current(ticket) && api==server && opened && server.nativeAccess()) matchVideo(song);
        };
        if (!server.nativeAccess()) { renew(retry); return; }
        toast(s(R.string.loading));
        requests.execute(() -> {
            try {
                List<Item> found=server.videosFor(song);
                post(() -> {
                    if (!active || api!=server || !videoSession.current(ticket) || music==null || music.current!=song || !opened) return;
                    if (found.isEmpty()) { toast(s(R.string.no_video)); return; }
                    if (found.size()==1) { playVideo(found.get(0)); return; }
                    String[] names=new String[found.size()];
                    for (int n=0;n<names.length;n++) names[n]=found.get(n).title+"   ·   "+found.get(n).artist;
                    new AlertDialog.Builder(this).setTitle(s(R.string.video_title)).setItems(names,
                            (d,n) -> {
                                if (api==server && videoSession.current(ticket) && music!=null && music.current==song && opened)
                                    playVideo(found.get(n));
                            })
                            .setNegativeButton(s(R.string.cancel),null).show();
                });
            } catch(Exception error) {
                post(() -> {
                    if (api!=server || !videoSession.current(ticket) || !active) return;
                    if (!server.nativeAccess()) renew(retry); else toast(problem(error));
                });
            }
        });
    }
    private void playVideo(Item clip) {
        Library server=api;
        if (server==null || !active || music==null || video!=null || clip.kind!=Section.VIDEOS) return;
        int ticket=videoSession.request();
        if (ticket==0) return;
        if (!server.nativeAccess()) {
            renew(() -> {
                if (videoSession.current(ticket) && api==server && server.nativeAccess()) playVideo(clip);
            });
            return;
        }
        music.pause();
        video=new VideoPlayer(this,server,clip,requests);
        video.setOnDismissListener(ignored -> { video=null; if (api==server) updateGenre(); });
        video.show();
    }
    private void carAccess() {
        if (CarBrowserService.enabled(this)) {
            CarBrowserService.setEnabled(this,false);
            return;
        }
        new AlertDialog.Builder(this).setTitle(s(R.string.car_allow)).setMessage(s(R.string.car_prompt))
                .setNegativeButton(s(R.string.cancel),null).setPositiveButton(s(R.string.allow),(d,i) -> {
                    CarBrowserService.setEnabled(this,true);
                    toast(s(R.string.car_on));
                }).show();
    }
    private void studio() {
        long now=SystemClock.elapsedRealtime();
        if (!showStudio || api==null || !api.nativeAccess() || now-studioOpened<1000) return;
        studioOpened=now;
        try { startActivity(new Intent(Intent.ACTION_VIEW,Uri.parse(api.base+"/#studio"))
                .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP)
                .putExtra(android.provider.Browser.EXTRA_APPLICATION_ID,getPackageName())); }
        catch (ActivityNotFoundException e) { toast(s(R.string.no_browser)); }
    }
    private void menu(View anchor) {
        PopupMenu popup = new PopupMenu(this,anchor);
        if (showStudio && api.nativeAccess()) popup.getMenu().add(0,6,0,s(R.string.studio)).setContentDescription(s(R.string.open_studio));
        popup.getMenu().add(0,1,0,s(R.string.reload));
        popup.getMenu().add(0,7,1,s(R.string.cache_title));
        if (!api.nativeAccess()) popup.getMenu().add(0,8,1,s(R.string.renew));
        if (music.current!=null) popup.getMenu().add(0,2,1,s(R.string.stop_player));
        popup.getMenu().add(0,4,2,s(R.string.language_picker));
        if (TvMode.optional(this))
            popup.getMenu().add(0,9,2,s(R.string.television)).setCheckable(true).setChecked(tv);
        popup.getMenu().add(0,5,3,s(R.string.car_allow)).setCheckable(true).setChecked(CarBrowserService.enabled(this));
        popup.getMenu().add(0,3,4,s(R.string.change_server));
        popup.setOnMenuItemClickListener(row -> {
            switch(row.getItemId()) {
                case 1: api.refreshIndex(); select(section,query); break;
                case 6: studio(); break;
                case 2: music.end(); break;
                case 3: logout(); break;
                case 4: switchLibraryLanguage(); break;
                case 5: carAccess(); break;
                case 7: cacheSettings(); break;
                case 8: renew(() -> library(api)); break;
                case 9: TvMode.manual(this,!tv); recreate(); break;
            }
            return true;
        });
        popup.show();
    }
    private void library(Library server) { library(server,false); }
    private void library(Library server,boolean keepPage) {
        if (api!=server) { cachedGenres=null; legacyLikes=false; }
        api = server;
        displayedSong=null;
        flinging=false;
        setAction(null);
        music.setLibrary(api);
        root.removeAllViews();
        home = box(false);
        home.setBackground(new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,
                new int[]{0xff122130,BG,BG}));
        boolean compact=getResources().getConfiguration().screenHeightDp<480;
        boolean broad=getResources().getConfiguration().screenWidthDp>=640;
        int screenWidth=getResources().getConfiguration().screenWidthDp;
        int inset=tv?Math.max(18,screenWidth/28):broad?24:14;
        int safe=tv?Math.max(10,getResources().getConfiguration().screenHeightDp/38):0;
        home.setPadding(dp(inset),dp(tv?safe:compact?0:5),dp(inset),dp(tv?safe:9));
        root.addView(home);
        LinearLayout header = put(home,box(true),FILL,compact?48:tv?54:64);
        ImageView mark = put(header,new ImageView(this),45,45);
        mark.setImageResource(R.drawable.logo);
        LinearLayout identity=put(header,box(false),broad?(tv?146:160):0,FILL,broad?0:1);
        identity.setPadding(dp(6),0,0,0);
        TextView brand=put(identity,line(s(R.string.app_name),22,TEXT,true),FILL,WRAP);
        brand.setSingleLine(true);
        brand.setEllipsize(android.text.TextUtils.TruncateAt.END);
        brand.setAutoSizeTextTypeUniformWithConfiguration(14,22,1,android.util.TypedValue.COMPLEX_UNIT_SP);
        orderLabel=compact?null:put(identity,line("",12,DIM,false),FILL,WRAP);
        remoteHint=tv && screenWidth>=940?put(header,line("",13,DIM,false),Words.english()?246:227,FILL):null;
        LinearLayout bar=box(true);
        if (broad) put(header,bar,0,48,1);
        if (tv) makePlayButton(header,48);
        View language=put(header,languageButton(true,this::switchLibraryLanguage),48,48);
        if (!keepPage) showStudio=false;
        if (!keepPage && server.nativeAccess()) requests.execute(() -> {
            try {
                boolean verified=server.currentAdmin();
                post(() -> {
                    if (api==server) showStudio=verified;
                });
            } catch (Exception ignored) { /* Hide the entry on an unverified session. */ }
        });
        ImageButton settings = menuButton=put(header,icon(R.drawable.more,s(R.string.more_options),() -> {}),48,48);
        settings.setOnClickListener(this::menu);
        gap(home,compact || tv?0:8);
        if (!broad) put(home,bar,FILL,48);
        bar.setBackground(surface(0xff172433,PANEL,dp(14),0xff293949));
        genreButton=put(bar,button("",this::pickGenre),Words.english()?94:85,FILL);
        genreButton.setAutoSizeTextTypeUniformWithConfiguration(11,14,1,android.util.TypedValue.COMPLEX_UNIT_SP);
        genreButton.setCompoundDrawablesRelative(null,null,glyph(R.drawable.down,MINT,14),null);
        initialButton=put(bar,button("A–Z",this::initialPicker),74,FILL);
        initialButton.setCompoundDrawablesRelative(null,null,glyph(R.drawable.down,MINT,14),null);
        if (!server.nativeAccess()) genreId=genreName="";
        updateGenre();
        search = put(bar,entry(s(R.string.search_hint),InputType.TYPE_CLASS_TEXT),0,FILL,1);
        search.setBackground(null);
        search.setPadding(dp(14),0,0,0);
        search.setTextSize(14);
        search.setImeOptions(EditorInfo.IME_ACTION_SEARCH);
        search.setOnEditorActionListener((v,id,event) -> { search(); return true; });
        clearSearch=put(bar,icon(R.drawable.clear,s(R.string.clear_search),() -> {
            search.setText("");
            if (!query.isEmpty()) select(searchSection(),"");
        }),42,46);
        pad(clearSearch,11,11);
        clearSearch.setColorFilter(DIM);
        clearSearch.setVisibility(GONE);
        search.addTextChangedListener(new OnTextChange() {
            @Override public void afterTextChanged(Editable value) {
                clearSearch.setVisibility(value.length()==0?GONE:VISIBLE);
                ui.removeCallbacks(typeAhead);
                if (!tv && search.hasFocus()) ui.postDelayed(typeAhead,420);
            }
        });
        ImageButton searchButton=put(bar,icon(R.drawable.search,s(R.string.search),this::search),48,FILL);
        searchButton.setColorFilter(MINT);
        pad(searchButton,12,12);
        if (tv) {
            Runnable toTab=() -> currentTab().requestFocus();
            if (broad) loop(null,toTab,genreButton,initialButton,search,clearSearch,searchButton,playList,language,settings);
            else {
                loop(null,null,playList,language,settings);
                loop(null,toTab,genreButton,initialButton,search,clearSearch,searchButton);
            }
        }
        gap(home,compact?4:tv?8:14);
        LinearLayout actions=put(home,box(true),FILL,broad && !tv?54:48);
        tabs=put(actions,box(true),0,FILL,1);
        tabs.setBaselineAligned(false);
        String[] titles={s(R.string.songs),s(R.string.artists),s(R.string.my_music),"MV",s(R.string.shuffle)};
        for (int i=0;i<titles.length;i++) {
            Section tab=Section.values()[i];
            TextView switcher=put(tabs,button(titles[i],() -> {
                if (tv && section==tab && tab!=Section.RANDOM && artistId.isEmpty() && artistInitial.isEmpty() &&
                        query.isEmpty() && search.length()==0 && pageFailure==null && (!items.isEmpty() || loading)) {
                    focusSongs();
                    return;
                }
                artistId=artistName="";
                artistInitial="";
                select(tab,"",tab==Section.RANDOM);
            }),0,FILL,tab==Section.FAVORITES && !broad?1.35f:1f);
            pad(switcher,1,0);
            switcher.setContentDescription(titles[i]);
            switcher.setAutoSizeTextTypeUniformWithConfiguration(11,broad?18:16,1,android.util.TypedValue.COMPLEX_UNIT_SP);
        }
        if (tv) loopRow(tabs,null,this::belowTabs);
        else {
            put(actions,new Space(this),9,1);
            makePlayButton(actions,broad?54:48);
        }
        gap(home,compact?3:8);
        directoryBar=put(home,box(true),FILL,broad?54:48);
        directoryBar.setBaselineAligned(false);
        directoryBar.setVisibility(GONE);
        artistChip=put(home,button("",() -> select(Section.ARTISTS,artistSearch)),FILL,48);
        artistChip.setGravity(Gravity.CENTER_VERTICAL);
        lead(artistChip,R.drawable.back,MINT,22);
        artistChip.setBackground(surface(0xff13353b,0xff152536,dp(12),0xff284452));
        pad(artistChip,14,0);
        hint = put(home,text("",15,DIM,false),FILL,0,1);
        hint.setGravity(Gravity.CENTER);
        if (tv) { hint.setFocusable(true); remoteControl(hint); }
        hint.setOnClickListener(v -> retryPage(false));
        list = put(home,new ListView(this),FILL,0,1);
        list.setDivider(null);
        list.setVerticalScrollBarEnabled(false);
        list.setItemsCanFocus(false);
        list.setSelector(remoteFocus(list,false));
        list.setDrawSelectorOnTop(true);
        list.setDefaultFocusHighlightEnabled(false);
        list.setOnItemClickListener((parent,row,index,id) -> {
            if (index==items.size()) {
                if (footer.isEnabled()) retryPage(true);
            } else if (index>=0 && index<items.size() && row instanceof Row && ((Row)row).boundItem==items.get(index))
                playAt(index);
        });
        list.setOnItemLongClickListener((parent,row,index,id) -> {
            if (index<0 || index>=items.size() || items.get(index).kind!=Section.TRACKS) return false;
            songMenu(row,items.get(index));
            return true;
        });
        footer = button(s(R.string.load_more),() -> retryPage(true));
        // ListView may mirror its adapter's enabled state to the footer row during layout.
        // Keep the action inside a separate row so only load() can enable the button.
        FrameLayout footerRow = new FrameLayout(this);
        footerRow.setLayoutParams(new AbsListView.LayoutParams(FILL,dp(52)));
        footerRow.addView(footer,new FrameLayout.LayoutParams(FILL,FILL));
        list.addFooterView(footerRow,null,true);
        rows = new Rows();
        list.setAdapter(rows);
        if (tv) {
            setupRemote(footerRow);
            loop(() -> currentTab().requestFocus(),this::focusSongs,artistChip);
            loop(this::aboveSongs,this::focusBottom,hint);
        }
        list.setOnScrollListener(new AbsListView.OnScrollListener() {
            private boolean pageQueued;
            @Override public void onScrollStateChanged(AbsListView view,int state) {
                if (view!=list) return;
                flinging=state==SCROLL_STATE_FLING;
                scheduleCovers();
            }
            @Override public void onScroll(AbsListView view,int first,int visible,int total) {
                if (view!=list) return;
                scheduleCovers();
                // Leave one more screen of headroom for a held D-pad key.
                int trigger=TvPolicy.prefetchAt(items.size(),visible,tv);
                if (!pageQueued && first>0 && first+visible-1>=trigger && hasMore && !loading && pageFailure==null) {
                    pageQueued=true;
                    int ticket=pageId;
                    ui.post(() -> {
                        pageQueued=false;
                        if (view==list && ticket==pageId && !loading && hasMore && pageFailure==null && active &&
                                list.getLastVisiblePosition()>=trigger) load(true);
                    });
                }
            }
        });
        resumeCard=put(home,button("",this::resumeSaved),FILL,58);
        resumeCard.setGravity(Gravity.CENTER_VERTICAL);
        resumeCard.setPadding(dp(14),0,dp(14),0);
        lead(resumeCard,R.drawable.play,MINT,23);
        resumeCard.setBackground(surface(0xff14313b,0xff162736,dp(14),0xff314959));
        makeMini();
        makePlayer();
        if (keepPage) {
            displaySection(section,query);
            renderPage();
        } else select(section,query);
        refresh();
        expand(opened && music.current!=null);
    }
    private void makePlayButton(LinearLayout parent,int size) {
        playList=put(parent,icon(R.drawable.play,s(R.string.play_list),() -> playAt(0)),size,size);
        accent(playList,size/2);
        playList.setColorFilter(INK);
    }
    private View currentTab() {
        return tabs.getChildAt((artistId.isEmpty()?section:Section.ARTISTS).ordinal());
    }
    private void focusSongs() {
        if (opened || api==null || list==null || !tv) return;
        if (items.isEmpty()) {
            enterPage=loading;
            (hint.isShown() && hint.isEnabled()?hint:currentTab()).requestFocus();
            return;
        }
        list.requestFocus();
        if (list.getSelectedItemPosition()==AdapterView.INVALID_POSITION)
            list.setSelection(Math.max(0,Math.min(items.size()-1,list.getFirstVisiblePosition())));
    }
    private void belowTabs() {
        if (directoryBar.isShown() || artistChip.isShown()) aboveSongs();
        else focusSongs();
    }
    private void aboveSongs() {
        if (directoryBar.isShown()) directoryBar.getChildAt(section==Section.FAVORITES?
                mineIndex():section==Section.ARTISTS?groupIndex:mvIndex).requestFocus();
        else if (artistChip.isShown()) artistChip.requestFocus();
        else currentTab().requestFocus();
    }
    private boolean focusBottom() {
        return (mini.isShown() && miniOpen.requestFocus()) ||
                (resumeCard.isShown() && resumeCard.isEnabled() && resumeCard.requestFocus());
    }
    private void loopRow(LinearLayout row,Runnable up,Runnable down) {
        View[] controls=new View[row.getChildCount()];
        for (int i=0;i<controls.length;i++) controls[i]=row.getChildAt(i);
        loop(up,down,controls);
    }
    private void loop(Runnable up,Runnable down,View... controls) {
        java.util.function.IntPredicate available=i -> controls[i].isShown() &&
                controls[i].isEnabled() && controls[i].isFocusable();
        for (int i=0;i<controls.length;i++) {
            final int index=i;
            controls[i].setOnKeyListener((v,code,key) -> {
                boolean pressed=key.getAction()==KeyEvent.ACTION_DOWN;
                if (code==KeyEvent.KEYCODE_DPAD_LEFT || code==KeyEvent.KEYCODE_DPAD_RIGHT) {
                    int step=code==KeyEvent.KEYCODE_DPAD_LEFT?-1:1;
                    // Let the editor move the caret up to either edge.
                    if (v==search && (step<0?search.getSelectionStart()>0:search.getSelectionEnd()<search.length()))
                        return false;
                    if (horizontal.move(step,pressed,key.getRepeatCount(),key.getEventTime())) {
                        int next=TvPolicy.next(index,controls.length,step,available);
                        if (next!=index) controls[next].requestFocus();
                    }
                    return true;
                }
                Runnable action=code==KeyEvent.KEYCODE_DPAD_UP?up:code==KeyEvent.KEYCODE_DPAD_DOWN?down:null;
                if (action==null) return false;
                if (pressed) action.run();
                return true;
            });
        }
    }
    private void setAction(Row row) {
        if (actionRow!=null) actionRow.heart.setActivated(false);
        actionRow=row;
        if (row!=null) row.heart.setActivated(true);
    }
    private void setupRemote(FrameLayout footerRow) {
        tvRowHeight=dp(64);
        list.setOverScrollMode(OVER_SCROLL_NEVER);
        list.setVerticalFadingEdgeEnabled(false);
        list.addOnLayoutChangeListener((v,left,top,right,bottom,ol,ot,or,ob) -> {
            int h=bottom-top;
            if (v!=list || h<dp(60) || h==ob-ot) return;
            int minimum=dp(getResources().getConfiguration().screenHeightDp>=650?68:60);
            tvRowHeight=TvPolicy.rowHeight(h,minimum);
            footerRow.getLayoutParams().height=tvRowHeight;
            for (int i=0;i<list.getChildCount();i++) {
                View child=list.getChildAt(i);
                child.getLayoutParams().height=tvRowHeight;
                child.requestLayout();
            }
            list.setPadding(0,0,0,h%tvRowHeight);
            list.requestLayout();
        });
        list.setOnFocusChangeListener((v,focused) -> { if (!focused) setAction(null); });
        list.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
            @Override public void onItemSelected(AdapterView<?> parent,View view,int index,long id) {
                if (actionRow!=view) setAction(null);
            }
            @Override public void onNothingSelected(AdapterView<?> parent) { setAction(null); }
        });
        list.setOnKeyListener(new View.OnKeyListener() {
            private View pressed;
            private int position;
            private Item target;
            @Override public boolean onKey(View source,int code,KeyEvent key) {
                int n=list.getSelectedItemPosition();
                View row=list.getSelectedView();
                boolean down=key.getAction()==KeyEvent.ACTION_DOWN;
                if (code==KeyEvent.KEYCODE_DPAD_CENTER || code==KeyEvent.KEYCODE_ENTER ||
                        code==KeyEvent.KEYCODE_NUMPAD_ENTER || code==KeyEvent.KEYCODE_BUTTON_A) {
                    if (down && key.getRepeatCount()==0) {
                        pressed=row;
                        position=n;
                        target=row instanceof Row?((Row)row).boundItem:null;
                    } else if (key.getAction()==KeyEvent.ACTION_UP) {
                        boolean valid=!key.isCanceled() && row!=null && row==pressed && n==position &&
                                (row==footerRow || (n>=0 && n<items.size() && items.get(n)==target));
                        pressed=null;
                        target=null;
                        if (valid && actionRow!=null && row==actionRow) {
                            if (actionRow.heart.isEnabled()) actionRow.heart.performClick();
                            setAction(null);
                        } else if (valid) list.performItemClick(row,n,list.getItemIdAtPosition(n));
                    }
                    return true;
                }
                if (down) pressed=null;
                if (code==KeyEvent.KEYCODE_DPAD_LEFT || code==KeyEvent.KEYCODE_DPAD_RIGHT) {
                    int step=code==KeyEvent.KEYCODE_DPAD_LEFT?-1:1;
                    if (!horizontal.move(step,down,key.getRepeatCount(),key.getEventTime())) return true;
                    if (actionRow!=null) setAction(null);
                    else if (step<0) currentTab().requestFocus();
                    else if (row instanceof Row && ((Row)row).boundItem.kind==Section.TRACKS) {
                        if (((Row)row).heart.isEnabled()) setAction((Row)row);
                    } else if (!focusBottom()) currentTab().requestFocus();
                    return true;
                }
                if (!down) return false;
                if (code==KeyEvent.KEYCODE_DPAD_DOWN && actionRow!=null && focusBottom()) return true;
                if (code==KeyEvent.KEYCODE_DPAD_UP || code==KeyEvent.KEYCODE_DPAD_DOWN) setAction(null);
                if (code==KeyEvent.KEYCODE_DPAD_UP && n<=0) {
                    aboveSongs();
                    return true;
                }
                if (code==KeyEvent.KEYCODE_DPAD_DOWN && n>=items.size()-1 && !footer.isEnabled()) {
                    if (!loading) focusBottom();
                    return true;
                }
                // Let ListView handle repeat acceleration and normal vertical scrolling.
                return false;
            }
        });
    }
    private void directoryFilters() {
        boolean people=section==Section.ARTISTS;
        boolean visible=api!=null && api.directoryFilters() && (people || section==Section.VIDEOS);
        directoryBar.removeAllViews();
        if (section==Section.FAVORITES) {
            mineBar();
            return;
        }
        directoryBar.setVisibility(visible?VISIBLE:GONE);
        if (!visible) return;
        int[] labels=people?GROUP_LABELS:MV_LABELS;
        for (int i=0;i<labels.length;i++) {
            final int option=i;
            TextView item=put(directoryBar,button(s(labels[i]),() -> {
                if (people) groupIndex=option; else mvIndex=option;
                select(section,search.getText().toString().trim());
            }),0,FILL,people && (i==1 || i==2)?1.4f:1f);
            pad(item,1,0);
            item.setAutoSizeTextTypeUniformWithConfiguration(10,15,1,android.util.TypedValue.COMPLEX_UNIT_SP);
            boolean chosen=i==(people?groupIndex:mvIndex);
            paint(item,chosen?0xff173f3e:Color.TRANSPARENT,13);
            item.setTextColor(chosen?MINT:DIM);
            item.setSelected(chosen);
        }
        if (people) {
            TextView order=put(directoryBar,button(s(ORDER_LABELS[sortIndex]),this::chooseOrder),0,FILL,1.8f);
            order.setContentDescription(s(R.string.artist_order)+" · "+order.getText());
            order.setAutoSizeTextTypeUniformWithConfiguration(10,15,1,android.util.TypedValue.COMPLEX_UNIT_SP);
            order.setCompoundDrawablesRelative(null,null,glyph(R.drawable.down,MINT,14),null);
            pad(order,3,0);
        }
        if (tv) loopRow(directoryBar,() -> currentTab().requestFocus(),this::focusSongs);
    }
    private void chooseOrder() {
        keyboardOff();
        ui.removeCallbacks(typeAhead);
        String[] options=new String[ORDER_LABELS.length];
        for (int i=0;i<options.length;i++) options[i]=s(ORDER_LABELS[i]);
        new AlertDialog.Builder(this).setTitle(s(R.string.artist_order))
                .setSingleChoiceItems(options,sortIndex,(dialog,i) -> {
                    sortIndex=i;
                    dialog.dismiss();
                    select(Section.ARTISTS,search.getText().toString().trim());
                }).setNegativeButton(s(R.string.cancel),null).show();
    }
    private void initialPicker() {
        keyboardOff();
        AlertDialog.Builder sheet=new AlertDialog.Builder(this).setTitle(s(R.string.artists));
        LinearLayout panel=box(false);
        pad(panel,14,6);
        ScrollView scroll=new ScrollView(this);
        scroll.addView(panel);
        AlertDialog popup=sheet.setView(scroll).setNegativeButton(s(R.string.cancel),null).create();
        String alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ#";
        for (int i=0;i<28;i++) {
            if (i%5==0) put(panel,box(true),FILL,50);
            LinearLayout row=(LinearLayout)panel.getChildAt(panel.getChildCount()-1);
            String letter=i==0?"":alphabet.substring(i-1,i);
            TextView option=put(row,button(i==0?"A–Z":letter,() -> {
                popup.dismiss();
                artistInitial=letter;
                select(Section.ARTISTS,search.getText().toString().trim());
            }),0,48,1);
            if (artistInitial.equals(letter)) { accent(option,16); option.setTextColor(INK); }
            else paint(option,Color.TRANSPARENT,16);
        }
        if (tv) for (int i=0;i<panel.getChildCount();i++) loopRow((LinearLayout)panel.getChildAt(i),null,null);
        popup.show();
    }
    private void updateGenre() {
        boolean allowed=api!=null && section==Section.TRACKS;

        genreButton.setVisibility(allowed?VISIBLE:GONE);
        initialButton.setVisibility(section==Section.ARTISTS?VISIBLE:GONE);
        initialButton.setText(artistInitial.isEmpty()?"A–Z":artistInitial);
        String label=genreId.isEmpty()?s(R.string.genres):genreName;
        genreButton.setText(label);
        genreButton.setContentDescription(genreId.isEmpty()?label:s(R.string.genres)+" · "+label);
        paint(genreButton,genreId.isEmpty()?0xff1b3040:0xff17464a,14);
    }
    // Open the chooser first. A separate cancellable request keeps it usable even
    // when a page, album artwork and lyrics are already being fetched.
    private abstract class ChoicePanel<T> {
        final Library server=api;
        private final AlertDialog dialog;
        private final ListView choices;
        private final TextView note;
        private Library.BrowseRequest request;
        private final Runnable timeout=() -> {
            stopRead();
            message(s(R.string.filter_timeout));
        };
        ChoicePanel(int title,int shortcut,Runnable action) {
            LinearLayout panel=box(false);
            pad(panel,12,6);
            note=put(panel,text("",15,DIM,false),FILL,WRAP);
            note.setAccessibilityLiveRegion(ACCESSIBILITY_LIVE_REGION_POLITE);
            pad(note,12,12);
            choices=put(panel,new ListView(MainActivity.this),FILL,WRAP);
            choices.setChoiceMode(ListView.CHOICE_MODE_SINGLE);
            choices.setOnItemClickListener((p,v,i,id) -> {
                if (!current()) return;
                close();
                choose(i);
            });
            dialog=new AlertDialog.Builder(MainActivity.this).setTitle(s(title)).setView(panel)
                    .setNeutralButton(s(shortcut),(d,i) -> { if (active && server==api) action.run(); })
                    .setPositiveButton(s(R.string.filter_reload),null)
                    .setNegativeButton(s(R.string.cancel),null).create();
            dialog.setOnDismissListener(d -> {
                stopRead();
                if (chooser==this) chooser=null;
            });
        }
        abstract T read() throws Exception;
        abstract void show(T value);
        abstract void choose(int index);
        private boolean current() {
            return active && chooser==this && server==api && dialog.isShowing();
        }
        void open(T cached) {
            if (chooser!=null || !active || server==null) return;
            chooser=this;
            dialog.show();
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
                if (!server.nativeAccess()) {
                    close();
                    renew(() -> open(null));
                } else loadChoices();
            });
            if (cached==null) loadChoices(); else show(cached);
        }
        void close() {
            stopRead();
            if (chooser==this) chooser=null;
            dialog.dismiss();
        }
        private void stopRead() {
            ui.removeCallbacks(timeout);
            if (request!=null) request.cancel();
            request=null;
        }
        private void message(String value) {
            note.setText(value);
            note.setVisibility(VISIBLE);
            choices.setVisibility(GONE);
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(request==null);
        }
        void rows(String[] labels,int checked,int empty) {
            if (labels.length==0) { message(s(empty)); return; }
            note.setVisibility(GONE);
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(true);
            choices.setVisibility(VISIBLE);
            choices.setAdapter(new ArrayAdapter<>(MainActivity.this,android.R.layout.simple_list_item_single_choice,labels));
            if (checked>=0) {
                choices.setItemChecked(checked,true);
                choices.setSelection(checked);
            }
            if (tv) choices.requestFocus();
        }
        private void loadChoices() {
            if (!current() || request!=null) return;
            Library.BrowseRequest pending=request=new Library.BrowseRequest();
            message(s(R.string.loading));
            ui.postDelayed(timeout,9000);
            pickers.execute(() -> {
                try {
                    T value=pending.run(this::read);
                    post(() -> {
                        if (!current() || request!=pending) return;
                        ui.removeCallbacks(timeout);
                        request=null;
                        show(value);
                    });
                } catch (Exception e) {
                    post(() -> {
                        if (!current() || request!=pending) return;
                        ui.removeCallbacks(timeout);
                        request=null;
                        message(e instanceof java.net.SocketTimeoutException?s(R.string.filter_timeout):
                                e instanceof Library.Error && ((Library.Error)e).code==404?s(R.string.server_update):problem(e));
                    });
                }
            });
        }
    }
    private void pickGenre() {
        if (api==null || chooser!=null) return;
        if (!api.nativeAccess()) { renew(this::pickGenre); return; }
        keyboardOff();
        ui.removeCallbacks(typeAhead);
        new ChoicePanel<List<Library.Genre>>(R.string.genres,R.string.all_genres,() -> applyGenre(null)) {
            List<Library.Genre> values;
            @Override List<Library.Genre> read() throws Exception { return server.genres(); }
            @Override void show(List<Library.Genre> genres) {
                if (genres!=cachedGenres) {
                    cachedGenres=genres;
                    genresUntil=SystemClock.elapsedRealtime()+120000;
                }
                values=genres;
                int checked=-1;
                String[] labels=new String[genres.size()];
                for (int i=0;i<genres.size();i++) {
                    Library.Genre row=genres.get(i);
                    labels[i]=row.name+"    "+row.count;
                    if (row.id.equals(genreId)) checked=i;
                }
                rows(labels,checked,R.string.empty_genres);
            }
            @Override void choose(int index) { applyGenre(values.get(index)); }
        }.open(SystemClock.elapsedRealtime()<genresUntil?cachedGenres:null);
    }
    private void applyGenre(Library.Genre choice) {
        genreId=choice==null?"":choice.id;
        genreName=choice==null?"":choice.name;
        select(Section.TRACKS,search.getText().toString().trim());
    }
    // Keep the original Favorites slot and its TV focus ring. Personal views
    // have their own page cursor, independent of the active playback queue.
    private int mineIndex() { return "list".equals(mineView)?2:"recent".equals(mineView)?1:0; }
    private String mineTitle() {
        return mineIndex()==2?mineName:s(mineIndex()==1?R.string.recent:R.string.favorites);
    }
    private void mineBar() {
        directoryBar.setVisibility(VISIBLE);
        int[] names={R.string.favorites,R.string.recent,R.string.my_lists};
        for (int i=0;i<names.length;i++) {
            int n=i;
            TextView item=put(directoryBar,button(s(names[i]),() -> {
                if (n==2) pickPlaylist(null);
                else if (n==1) renew(() -> personal("recent",null));
                else personal("favorites",null);
            }),0,FILL,i==0?1:1.35f);
            pad(item,2,0);
            if (n==2) item.setCompoundDrawablesRelative(null,null,glyph(R.drawable.down,MINT,14),null);
            item.setAutoSizeTextTypeUniformWithConfiguration(10,15,1,android.util.TypedValue.COMPLEX_UNIT_SP);
            boolean chosen=n==mineIndex();
            paint(item,chosen?0xff173f3e:Color.TRANSPARENT,13);
            item.setTextColor(chosen?MINT:DIM);
            item.setSelected(chosen);
        }
        if (tv) loopRow(directoryBar,() -> currentTab().requestFocus(),this::focusSongs);
    }
    private void personal(String view,Library.Playlist playlist) {
        mineView=view;
        mineList=playlist==null?0:playlist.id;
        mineName=playlist==null?"":playlist.name;
        select(Section.FAVORITES,"");
    }
    private void pickPlaylist(Item song) {
        if (api==null || chooser!=null) return;
        if (!api.nativeAccess()) { renew(() -> pickPlaylist(song)); return; }
        ui.removeCallbacks(typeAhead);
        keyboardOff();
        new ChoicePanel<Library.Mine>(song==null?R.string.my_lists:R.string.add_list,
                R.string.new_list,() -> newPlaylist(song)) {
            List<Library.Playlist> lists;
            @Override Library.Mine read() throws Exception { return server.mine(); }
            @Override void show(Library.Mine mine) {
                lists=mine.lists;
                String[] labels=new String[lists.size()];
                int checked=-1;
                for (int i=0;i<lists.size();i++) {
                    Library.Playlist value=lists.get(i);
                    labels[i]=(song!=null && value.ids.contains(song.id)?"✓  ":"")+value.name+"  ·  "+
                            count(R.plurals.track_count,value.ids.size());
                    if (song==null && mineList==value.id) checked=i;
                }
                rows(labels,checked,R.string.empty_lists);
            }
            @Override void choose(int index) {
                Library.Playlist list=lists.get(index);
                if (song==null) personal("list",list);
                else if (list.ids.contains(song.id)) toast(s(R.string.already_in_list));
                else changePlaylist(list.id,song,true);
            }
        }.open(null);
    }
    private void newPlaylist(Item song) {
        Library owner=api;
        if (owner==null || !active) return;
        EditText name=entry(s(R.string.list_name),InputType.TYPE_CLASS_TEXT);
        name.setImeOptions(EditorInfo.IME_ACTION_DONE);
        LinearLayout pane=box(false);
        pad(pane,20,8);
        put(pane,name,FILL,54);
        TextView error=put(pane,text("",14,ERR,false),FILL,WRAP);
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle(s(R.string.new_list)).setView(pane)
                .setNegativeButton(s(R.string.cancel),null).setPositiveButton(s(R.string.create_list),null).show();
        Button save=dialog.getButton(AlertDialog.BUTTON_POSITIVE);
        name.setOnEditorActionListener((v,i,key) -> {
            if (i!=EditorInfo.IME_ACTION_DONE) return false;
            save.performClick();
            return true;
        });
        save.setOnClickListener(v -> {
            if (api!=owner || !save.isEnabled()) return;
            String value=name.getText().toString().trim();
            if (value.isEmpty() || value.codePointCount(0,value.length())>48) {
                error.setText(s(R.string.list_name_limit));
                return;
            }
            save.setEnabled(false);
            name.setEnabled(false);
            error.setText("");
            save.setText(s(R.string.loading));
            requests.execute(() -> {
                try {
                    owner.createPlaylist(value,song==null?"":song.id);
                    post(() -> {
                        if (api!=owner || !dialog.isShowing()) return;
                        dialog.dismiss();
                        toast(s(song==null?R.string.created_list:R.string.added_list));
                        if (active && song==null) pickPlaylist(null);
                        else if (viewingPlaylist() && mineName.equals(value)) select(section,"");
                    });
                } catch (Exception e) {
                    post(() -> {
                        if (api!=owner || !dialog.isShowing()) return;
                        error.setText(problem(e));
                        save.setText(s(R.string.create_list));
                        save.setEnabled(true);
                        name.setEnabled(true);
                    });
                }
            });
        });
        name.requestFocus();
    }
    private boolean viewingPlaylist() { return section==Section.FAVORITES && mineIndex()==2; }
    private void changePlaylist(int id,Item song,boolean add) {
        Library owner=api;
        if (owner==null) return;
        if (!owner.nativeAccess()) { renew(() -> changePlaylist(id,song,add)); return; }
        requests.execute(() -> {
            try {
                owner.changePlaylist(id,song.id,add);
                post(() -> {
                    if (api!=owner) return;
                    toast(s(add?R.string.added_list:R.string.removed_list));
                    if (viewingPlaylist() && mineList==id) select(section,"");
                });
            } catch (Exception e) {
                post(() -> { if (api==owner) toast(problem(e)); });
            }
        });
    }
    private void playlistActions(PopupMenu menu,Item song) {
        menu.getMenu().add(s(R.string.add_list)).setOnMenuItemClickListener(entry -> {
            pickPlaylist(song);
            return true;
        });
        if (viewingPlaylist() && itemIds.contains(song.id)) {
            int target=mineList;
            menu.getMenu().add(s(R.string.remove_list)).setOnMenuItemClickListener(entry -> {
                changePlaylist(target,song,false);
                return true;
            });
        }
    }
    private void songMenu(View anchor,Item song) {
        PopupMenu menu=new PopupMenu(this,anchor);
        playlistActions(menu,song);
        menu.show();
    }
    private Section searchSection() {
        return section==Section.VIDEOS || section==Section.ARTISTS?section:Section.TRACKS;
    }
    private boolean needsAuth() {
        return api!=null && !api.nativeAccess() && (section==Section.ARTISTS || section==Section.VIDEOS ||
                section==Section.FAVORITES && mineIndex()!=0 || !artistId.isEmpty());
    }
    private void retryPage(boolean more) {
        if (api==null || loading) return;
        switch (Library.retry(pageFailure,needsAuth())) {
            case LOGIN: returnToLogin(true); break;
            case VERIFY: renew(() -> library(api)); break;
            case RELOAD: if (more) load(true); else select(section,query); break;
        }
    }
    private final Runnable typeAhead=() -> {
        if (search==null || api==null || !active || opened || !search.hasFocus()) return;
        String term=search.getText().toString().trim();
        if (section==searchSection() && term.equals(query)) return;
        section=searchSection();
        query=term;
        highlightTab(section);
        items.clear();
        load(false);
    };
    private void search() {
        ui.removeCallbacks(typeAhead);
        String term=search.getText().toString().trim();
        if (section==searchSection() && query.equals(term) && pageFailure==null) {
            keyboardOff(); search.clearFocus(); return;
        }
        select(searchSection(),term);
    }
    private void select(Section tab,String value) { select(tab,value,false); }
    private void select(Section tab,String value,boolean autoPlay) {
        if (autoPlay && loading && tab==section && query.equals(value)) return;
        section=tab;
        if (tab!=Section.TRACKS) artistId=artistName="";
        if (tab!=Section.TRACKS || !api.nativeAccess()) genreId=genreName="";
        query=value;
        displaySection(tab,value);
        items.clear();
        load(false,autoPlay);
    }
    private void displaySection(Section tab,String value) {
        ui.removeCallbacks(typeAhead);
        keyboardOff();
        search.clearFocus();
        search.setText(value);
        highlightTab(tab);
        if (tv && !opened) currentTab().requestFocus();
    }
    private void highlightTab(Section tab) {
        if (remoteHint!=null) remoteHint.setText(tab==Section.ARTISTS || tab==Section.VIDEOS?"":s(R.string.tv_help));
        updateGenre();
        directoryFilters();
        artistChip.setVisibility(artistId.isEmpty()?GONE:VISIBLE);
        artistChip.setText(artistName+"   ·   "+s(R.string.artists));
        search.setHint(s(tab==Section.ARTISTS?R.string.find_artist:tab==Section.VIDEOS?R.string.find_video:R.string.search_hint));
        if (orderLabel!=null) orderLabel.setText(tab==Section.FAVORITES?mineTitle():s(tab==Section.RANDOM?R.string.shuffle:
                tab==Section.ARTISTS?R.string.artists:tab==Section.VIDEOS?R.string.video_title:
                !query.isEmpty()?R.string.search:
                !genreId.isEmpty()?R.string.genres:!artistId.isEmpty()?R.string.songs:R.string.classics_first));
        for (int i=0;i<tabs.getChildCount();i++) {
            TextView t=(TextView)tabs.getChildAt(i);
            boolean checked=i==(artistId.isEmpty()?tab:Section.ARTISTS).ordinal();
            paint(t,checked?0xff163139:Color.TRANSPARENT,12);
            t.setTextColor(checked?MINT:DIM);
            if (getResources().getConfiguration().screenWidthDp>=(Words.english()?610:510) &&
                    getResources().getConfiguration().fontScale<=1.15f) {
                int[] icons={R.drawable.tracks,R.drawable.person,R.drawable.heart,R.drawable.video,R.drawable.shuffle};
                // Center the entire icon + label as a single line, not the text alone.
                SpannableString caption=new SpannableString("\ufffc\u2002"+t.getContentDescription());
                caption.setSpan(new android.text.style.ImageSpan(glyph(icons[i],checked?MINT:DIM,18)),0,1,
                        Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
                t.setText(caption);
            } else if (Words.english() && getResources().getConfiguration().screenWidthDp<430 &&
                    i==Section.RANDOM.ordinal()) {
                t.setText("");
                lead(t,i==Section.FAVORITES.ordinal()?R.drawable.heart:R.drawable.shuffle,checked?MINT:DIM,22);
                t.setCompoundDrawablePadding(0);
                if (t.getTag()==null) {
                    t.setTag(Boolean.TRUE);
                    t.addOnLayoutChangeListener((v,l,top,r,b,ol,ot,or,ob) -> {
                        int inset=Math.max(0,(r-l-dp(22))/2);
                        if (v.getPaddingStart()!=inset) v.setPaddingRelative(inset,0,0,0);
                    });
                }
            }
            t.setSelected(checked);
        }
    }
    private void renderPage() {
        boolean empty=items.isEmpty();
        boolean signIn=Library.retry(pageFailure,needsAuth())==Library.Retry.LOGIN;
        playList.setVisibility(section==Section.ARTISTS || section==Section.VIDEOS?GONE:VISIBLE);
        playList.setEnabled(!empty);
        playList.setAlpha(empty?0.42f:1f);
        list.setVisibility(empty?GONE:VISIBLE);
        hint.setVisibility(empty?VISIBLE:GONE);
        if (empty) {
            hint.setEnabled(!loading);
            hint.setTextColor(signIn?MINT:DIM);
            if (loading) hint.setText(s(R.string.loading_library));
            else if (signIn) hint.setText(s(R.string.expired_action));
            else if (needsAuth()) hint.setText(s(R.string.renew_prompt)+"\n"+s(R.string.renew));
            else if (pageFailure instanceof Library.Error && ((Library.Error)pageFailure).code==404)
                hint.setText(s(R.string.server_update)+"\n"+s(R.string.retry));
            else if (pageFailure!=null) hint.setText(problem(pageFailure)+"\n"+s(R.string.retry));
            else if (section==Section.VIDEOS || section==Section.ARTISTS)
                hint.setText(s(section==Section.ARTISTS?R.string.no_artists:R.string.no_video));
            else hint.setText(s(section==Section.FAVORITES?
                    (mineIndex()==2?R.string.empty_list:mineIndex()==1?R.string.empty_recent:R.string.empty_favorites):
                    query.isEmpty()?R.string.empty_library:R.string.no_results));
        } else {
            boolean actionable=!loading && (hasMore || pageFailure!=null);
            footer.setEnabled(actionable);
            footer.setText(loading?s(R.string.loading):signIn?s(R.string.sign_in_again):pageFailure!=null?s(R.string.failed_more):
                    hasMore?s(R.string.load_more):count(R.plurals.item_count,items.size()));
            footer.setTextColor(actionable?MINT:DIM);
        }
        if (!loading || empty) rows.notifyDataSetChanged();
    }
    private void load(boolean more) { load(more,false); }
    private void load(boolean more,boolean autoPlay) {
        if (browseRequest!=null) browseRequest.cancel();
        Library.BrowseRequest read=browseRequest=new Library.BrowseRequest();
        if (!more) {
            itemIds.clear();
            setAction(null);
            enterPage=tv && !opened && getCurrentFocus()==currentTab();
        }
        int ticket=++pageId, start=more?nextOffset:0, previousSize=items.size();
        int playTicket=playback.ticket();
        Library server = api;
        long auth=server.authRevision();
        Section tab = section;
        String view=mineView;
        int playlist=mineList;
        boolean personal=tab==Section.FAVORITES && (mineIndex()!=0 || (!legacyLikes && server.nativeAccess()));
        String term=query, filter=genreId,person=artistId,initial=artistInitial;
        String group=GROUPS[groupIndex],order=ORDERS[sortIndex],mvLang=MV_LANGS[mvIndex];
        loading=true;
        pageFailure=null;
        renderPage();
        requests.execute(() -> {
            try {
                List<Item> batch=read.run(() -> personal?server.mineSongs(view,playlist,start):
                        server.browse(tab,term,start,filter,person,initial,group,order,mvLang));
                post(() -> {
                    if (ticket!=pageId || api!=server) return;
                    for (Item row:batch) if (itemIds.add(row.id)) items.add(row);
                    loading=false;
                    updateGenre();
                    nextOffset=start+batch.size();
                    hasMore=tab!=Section.RANDOM && (tab!=Section.FAVORITES || personal) &&
                            batch.size()==Library.PAGE && items.size()>previousSize;
                    renderPage();
                    if (!more) list.setSelection(0);
                    if (!more && enterPage && active && !opened && getCurrentFocus()==currentTab()) focusSongs();
                    if (autoPlay && playback.allow(playTicket,active) && !items.isEmpty()) playAt(0);
                });
            } catch(Exception e) {
                post(() -> {
                    if (ticket!=pageId || api!=server) return;
                    loading=false;
                    if (auth!=server.authRevision() && Library.expired(e)) {
                        select(tab,term);
                        return;
                    }
                    if (personal && view.equals("favorites") && e instanceof Library.Error &&
                            ((Library.Error)e).code==404) {
                        legacyLikes=true;
                        select(tab,term);
                        return;
                    }
                    if (e instanceof Library.Error && ((Library.Error)e).issue==Library.Issue.REFRESH) {
                        toast(problem(e));
                        select(tab,term);
                        return;
                    }
                    pageFailure=e;
                    if (needsAuth() || Library.expired(e)) items.clear();
                    renderPage();
                    if (active && !opened && (Library.expired(e) ||
                            (!more && enterPage && getCurrentFocus()==currentTab()))) focusSongs();
                });
            }
        });
    }

    private void togglePlayback() {
        if (music==null || api==null) return;
        if (music.loginRequired()) returnToLogin(true);
        else music.toggle();
    }
    private void playAt(int index) {
        if (!active || music==null || api==null || index<0 || index>=items.size()) return;
        playback.cancel();
        keyboardOff();
        resumeTicket++;
        resuming=false;
        Item item=items.get(index);
        if (item.kind==Section.ARTISTS) {
            artistId=item.id;
            artistName=item.title;
            artistSearch=query;
            select(Section.TRACKS,"");
            return;
        }
        if (item.kind==Section.VIDEOS) { playVideo(item); return; }
        if (item==music.current) {
            if (music.loginRequired()) { returnToLogin(true); return; }
            if (!music.requested()) music.toggle();
        } else {
            startService(new Intent(this,PlaybackService.class));
            music.play(items,index);
        }
        if (music.current!=null) openSelection();
    }
    private boolean automaticLyrics() {
        android.content.res.Configuration config=getResources().getConfiguration();
        return !getPackageManager().hasSystemFeature(android.content.pm.PackageManager.FEATURE_AUTOMOTIVE) &&
                (config.uiMode & android.content.res.Configuration.UI_MODE_TYPE_MASK)!=
                        android.content.res.Configuration.UI_MODE_TYPE_CAR;
    }
    private void openSelection() {
        lyricMode=automaticLyrics();
        expand(true);
    }
    private void resumeSaved() {
        if (api==null || api.bookmark==null || music==null || music.current!=null || resuming) return;
        playback.cancel();
        Library server=api;
        Library.Bookmark mark=server.bookmark;
        int ticket=++resumeTicket;
        resuming=true;
        refresh();
        requests.execute(() -> {
            try {
                Item item=server.song(mark.id);
                post(() -> {
                    if (api!=server || ticket!=resumeTicket || music==null) return;
                    resuming=false;
                    if (!active || music.current!=null || mark!=server.bookmark) { refresh(); return; }
                    int at=item.duration>0 && mark.position>=item.duration*1000L ? 0 : mark.position;
                    startService(new Intent(this,PlaybackService.class));
                    music.continueFrom(item,at);
                    if (music.current!=null) openSelection();
                });
            } catch (Exception e) {
                post(() -> {
                    if (api!=server || ticket!=resumeTicket) return;
                    resuming=false;
                    if (Library.expired(e)) { returnToLogin(true); return; }
                    toast(problem(e));
                    refresh();
                });
            }
        });
    }
    private void favoriteButton(ImageButton button,Item song) {
        button.setImageResource(song.favorite?R.drawable.liked:R.drawable.heart);
        button.setColorFilter(song.favorite?0xffff938c:DIM);
        button.setContentDescription(s(song.favorite?R.string.unstar_song:R.string.star_song));
        button.setEnabled(!updating.contains(song.id));
        button.setAlpha(button.isEnabled()?1f:0.45f);
        button.setOnClickListener(v -> favorite(song));
    }
    private void favorite(Item song) {
        if (api==null || !updating.add(song.id)) return;
        boolean add=!song.favorite;
        Library server=api;
        refresh();
        requests.execute(() -> {
            Exception failure=null;
            try { server.favorite(song,add); }
            catch (Exception e) { failure=e; }
            Exception failed=failure;
            post(() -> {
                if (api!=server || music==null) return;
                updating.remove(song.id);
                if (failed!=null) toast(problem(failed));
                else {
                    for (Item row:items) if (row.id.equals(song.id)) row.favorite=add;
                    for (Item row:music.tracks()) if (row.id.equals(song.id)) row.favorite=add;
                    if (section==Section.FAVORITES && mineIndex()==0) select(Section.FAVORITES,"");
                    if (music.browser!=null) music.browser.refresh();
                }
                refresh();
            });
        });
    }
    private final class Row extends LinearLayout {
        Item boundItem;
        int boundIndex;
        boolean marked,starred,updatingStar,hasPicture;
        final ImageView picture;
        final TextView title, artist, album, time;
        final ImageButton heart,options;
        String thumbKey;
        Row() {
            super(MainActivity.this);
            setOrientation(HORIZONTAL);
            setGravity(Gravity.CENTER_VERTICAL);
            boolean wide=getResources().getConfiguration().screenWidthDp>=640;
            setLayoutParams(new AbsListView.LayoutParams(FILL,tv?tvRowHeight:dp(wide?74:64)));
            setDescendantFocusability(ViewGroup.FOCUS_BLOCK_DESCENDANTS);
            setPadding(dp(5),0,0,0);
            picture=put(this,art(9),tv?46:wide?52:44,tv?46:wide?52:44);
            LinearLayout labels=put(this,box(false),0,FILL,1);
            pad(labels,12,0);
            title=put(labels,line("",wide?19:16,TEXT,true),FILL,WRAP);
            gap(labels,3);
            artist=put(labels,line("",wide?15:13,DIM,false),FILL,WRAP);
            album=wide && (!tv || getResources().getConfiguration().screenWidthDp>=840)?
                    put(this,line("",15,DIM,false),0,FILL,.72f):null;
            if (album!=null) album.setPadding(0,0,dp(16),0);
            time = put(this,line("",wide?14:12,DIM,false),WRAP,FILL);
            heart=put(this,icon(R.drawable.heart,s(R.string.star_song),() -> {}),wide?58:48,wide?58:48);
            pad(heart,wide?15:13,wide?15:13);
            heart.setFocusable(false);
            options=tv?null:put(this,icon(R.drawable.more,s(R.string.more_options),() -> {}),48,48);
            if (options!=null) {
                options.setFocusable(false);
                pad(options,13,13);
                options.setOnClickListener(v -> {
                    if (boundItem!=null && boundItem.kind==Section.TRACKS) songMenu(v,boundItem);
                });
            }
            if (tv) heart.setForeground(remoteFocus(heart,true));
            time.setFontFeatureSettings("tnum");
        }
        void show(Item song,int index) {
            if (tv) getLayoutParams().height=tvRowHeight;
            if (actionRow==this && boundItem!=song) setAction(null);
            boolean artistRow=song.kind==Section.ARTISTS,videoRow=song.kind==Section.VIDEOS;
            boolean current=song.kind==Section.TRACKS && music!=null && music.current!=null && music.current.id.equals(song.id);
            boolean changing=updating.contains(song.id);
            if (boundItem==song && boundIndex==index && marked==current && starred==song.favorite &&
                    updatingStar==changing) return;
            boundItem=song;
            boundIndex=index;
            marked=current;
            starred=song.favorite;
            updatingStar=changing;
            paint(this,current?0xff122c33:Color.TRANSPARENT,12);
            title.setTextColor(current?MINT:TEXT);
            title.setCompoundDrawablesRelative(null,null,null,null);
            if (current) lead(title,R.drawable.tracks,MINT,16);
            title.setText(Words.title(song));
            String albumName=song.title.equalsIgnoreCase(song.album)?"":song.album;
            String quality=song.bitRate>0?song.format+" "+song.bitRate+"k":"";
            artist.setText(Words.artist(song)+(!quality.isEmpty()?"  ·  "+quality:
                    album!=null || albumName.isEmpty()?"":"  ·  "+albumName));
            if (album!=null) album.setText(albumName);
            time.setText(song.duration>0?time(song.duration*1000):"");
            time.setTextColor(current?MINT:DIM);
            if (options!=null) options.setVisibility(artistRow || videoRow?GONE:VISIBLE);
            if (artistRow || videoRow) {
                if (artistRow) {
                    int group=Arrays.asList(GROUPS).indexOf(song.artistGroup);
                    artist.setText(count(R.plurals.track_count,song.songs)
                            +(group>=0?"  ·  "+s(GROUP_LABELS[group]):""));
                }
                if (videoRow) lead(title,R.drawable.video,MINT,19);
                time.setText(artistRow?song.artist:song.size>0?formatBytes(song.size):"MV");
                time.setTextColor(MINT);
                heart.setImageResource(artistRow?R.drawable.back:R.drawable.play);
                heart.setRotation(artistRow?180:0);
                heart.setContentDescription(s(artistRow?R.string.songs:R.string.video_title));
                heart.setColorFilter(MINT);
                heart.setEnabled(true);
                heart.setAlpha(1);
                heart.setOnClickListener(v -> {
                    if (index<items.size() && items.get(index)==song) playAt(index);
                });
            } else {
                heart.setRotation(0);
                favoriteButton(heart,song);
            }
            thumbnail(this,song);
        }
    }
    private final class Rows extends BaseAdapter {
        @Override public int getCount() { return items.size(); }
        @Override public Item getItem(int i) { return items.get(i); }
        @Override public long getItemId(int i) { return i; }
        @Override public View getView(int i, View recycled, ViewGroup parent) {
            Row r = recycled==null ? new Row() : (Row)recycled;
            r.show(getItem(i),i);
            return r;
        }
    }
    private void thumbnail(Row row,Item item) {
        String key=item.art.isEmpty()?"empty/"+item.id:item.art;
        if (key.equals(row.thumbKey)) return;
        row.thumbKey=key;
        ImageView view=row.picture;
        Bitmap cached=cache.get(key);
        row.hasPicture=cached!=null;
        if (cached!=null) { view.setImageBitmap(cached); return; }
        view.setImageDrawable(placeholder(item));
        if (!item.art.isEmpty()) scheduleCovers();
    }
    private void scheduleCovers() {
        if (!active || opened || flinging || list==null) return;
        // Scroll and row binding can both fire many times per frame. Share one
        // timer, moving its deadline without repeatedly walking the UI queue.
        boolean pending=coversDue!=0;
        coversDue=SystemClock.uptimeMillis()+(tv?125:35);
        if (!pending) ui.postAtTime(loadCovers,coversDue);
    }
    // No per-row executor backlog. A rapid scroll only fetches the final viewport.
    private final Runnable loadCovers=this::loadVisibleCovers;
    private void loadVisibleCovers() {
        if (SystemClock.uptimeMillis()<coversDue) {
            ui.postAtTime(loadCovers,coversDue);
            return;
        }
        coversDue=0;
        Library server=api;
        if (server==null || !active || opened || flinging || list==null || !list.isShown()) return;
        for (int i=0;i<list.getChildCount();i++) {
            View view=list.getChildAt(i);
            if (!(view instanceof Row)) continue;
            Row row=(Row)view;
            Item song=row.boundItem;
            if (row.hasPicture || song==null || song.art.isEmpty()) continue;
            String key=song.art;
            Bitmap cover=cache.get(key);
            if (cover!=null) {
                row.picture.setImageBitmap(cover);
                row.hasPicture=true;
                continue;
            }
            Long retry=failedArt.get(key);
            if (pendingArt.size()>=2 || (retry!=null && retry>SystemClock.elapsedRealtime()) ||
                    !pendingArt.add(key)) continue;
            images.execute(() -> {
                Bitmap found=null;
                try { if (server==api) found=server.cover(song,144); }
                catch (Exception ignored) {}
                Bitmap image=found;
                post(() -> {
                    if (server!=api) return;
                    pendingArt.remove(key);
                    if (image==null) failedArt.put(key,SystemClock.elapsedRealtime()+60000);
                    else cache.put(key,image);
                    scheduleCovers();
                });
            });
        }
    }
    private Drawable placeholder(Item item) {
        if (item.kind==Section.ARTISTS && !item.title.trim().isEmpty())
            return new Monogram(item.title.trim());
        return new Landscape(item.artist+"|"+(item.album.isEmpty()?item.title:item.album));
    }
    private void makeMini() {
        boolean wide=getResources().getConfiguration().screenWidthDp>=640;
        mini=put(home,box(false),FILL,tv?65:wide?82:76);
        mini.setBackground(new RippleDrawable(ColorStateList.valueOf(0x2672e4cf),
                surface(0xff18323c,0xff1a2737,dp(16),0xff394d5a),shape(Color.WHITE,16)));
        mini.setElevation(dp(5));
        mini.setClipToOutline(true);
        LinearLayout row=put(mini,box(true),FILL,0,1);
        pad(row,10,0);
        mini.setFocusable(!tv);
        mini.setOnClickListener(v -> expand(true));
        mini.setContentDescription(s(R.string.open_player));
        miniArt=put(row,art(9),52,52);
        LinearLayout labels=put(row,box(false),0,FILL,1);
        miniOpen=labels;
        if (tv) {
            remoteControl(labels);
            labels.setFocusable(true);
            labels.setOnClickListener(v -> expand(true));
            labels.setContentDescription(s(R.string.open_player));
        }
        pad(labels,10,0);
        miniTitle=put(labels,line("",15,TEXT,true),FILL,WRAP);
        gap(labels,2);
        miniArtist=put(labels,line("",13,DIM,false),FILL,WRAP);
        if (wide) put(row,icon(R.drawable.prev,s(R.string.previous),() -> music.skip(-1)),54,54);
        miniToggle=put(row,icon(R.drawable.play,s(R.string.play),this::togglePlayback),48,48);
        miniToggle.setColorFilter(INK);
        accent(miniToggle,24);
        put(row,icon(R.drawable.next,s(R.string.next),() -> music.skip(1)),48,48);
        miniProgress=put(mini,new ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal),FILL,3);
        miniProgress.setProgressTintList(ColorStateList.valueOf(MINT));
        miniProgress.setProgressBackgroundTintList(ColorStateList.valueOf(0x30000000));
        if (tv) {
            loopRow(row,this::focusSongs,null);
            loop(this::focusSongs,null,resumeCard);
        }
    }
    private void makePlayer() {
        android.content.res.Configuration screen=getResources().getConfiguration();
        int width=screen.screenWidthDp,height=screen.screenHeightDp;
        boolean small=height<410;
        splitPlayer=width>=720 || (width>=470 && width>height);
        queuePreview=null;
        previewRows=null;
        previewList=null;
        int edge=tv?Math.max(22,width/28):width>=820?36:width>=380?24:16;
        player=box(false);
        tintPlayer(null);
        player.setPadding(dp(edge),dp(tv?height/38:small?0:6),dp(edge),dp(tv?height/38:small?4:16));
        root.addView(player);
        LinearLayout top=put(player,box(true),FILL,small?48:58);
        View collapse=put(top,icon(R.drawable.down,s(R.string.collapse),() -> expand(false)),48,48);
        LinearLayout title=put(top,box(true),0,FILL,1);
        title.setGravity(Gravity.CENTER);
        queue=put(title,button("",this::openQueue),WRAP,48);
        queue.setTextColor(TEXT);
        queue.setAutoSizeTextTypeUniformWithConfiguration(11,14,1,android.util.TypedValue.COMPLEX_UNIT_SP);
        lead(queue,R.drawable.queue,MINT,20);
        paint(queue,Color.TRANSPARENT,16);
        videoButton=put(top,icon(R.drawable.video,s(R.string.match_video),() -> {
            if (music!=null && music.current!=null) matchVideo(music.current);
        }),48,48);
        videoButton.setColorFilter(MINT);
        videoButton.setVisibility(width>=370?VISIBLE:GONE);
        ImageButton more=put(top,icon(R.drawable.more,s(R.string.more_options),() -> {}),48,48);
        more.setOnClickListener(this::playerMenu);
        if (tv) loop(null,null,collapse,queue,videoButton,more);

        LinearLayout stage=put(player,box(true),FILL,0,1);
        stage.setBaselineAligned(false);
        LinearLayout sleeve=put(stage,box(false),0,FILL,1);
        artworkBox=put(sleeve,new FrameLayout(this),FILL,0,1);
        int radius=small?12:19;
        bigArt=art(radius);
        bigArt.setElevation(dp(10));
        bigArt.setForeground(surface(0,0,dp(radius),0x2cffffff));
        artworkBox.addView(bigArt,new FrameLayout.LayoutParams(1,1,Gravity.CENTER));
        ImageView cover=bigArt;
        artworkBox.addOnLayoutChangeListener((v,l,t,r,b,ol,ot,or,ob) -> {
            int size=Math.min(dp(520),Math.min(r-l,b-t)-dp(small?6:16));
            if (size>0 && cover.getLayoutParams().width!=size)
                cover.setLayoutParams(new FrameLayout.LayoutParams(size,size,Gravity.CENTER));
        });
        bigArt.setFocusable(true);
        if (tv) remoteControl(bigArt);
        bigArt.setOnClickListener(v -> toggleLyrics());
        bigArt.setContentDescription(s(R.string.show_lyrics));

        if (splitPlayer) put(stage,new Space(this),width>=800?32:16,1);
        sideStage=put(stage,new FrameLayout(this),0,FILL,splitPlayer?1.14f:1);
        if (splitPlayer) {
            queuePreview=box(false);
            queuePreview.setGravity(Gravity.TOP);
            sideStage.addView(queuePreview);
            TextView upNext=put(queuePreview,line(s(R.string.queue_preview),small?14:17,TEXT,true),FILL,small?30:50);
            lead(upNext,R.drawable.queue,MINT,18);
            pad(upNext,10,0);
            previewRows=new QueueRows();
            previewList=makeQueueList(previewRows,null);
            put(queuePreview,previewList,FILL,0,1);
        }
        lyricPanel=box(false);
        sideStage.addView(lyricPanel);
        lyrics=put(lyricPanel,new LyricPane(this,splitPlayer,offset -> {
            if (music==null || music.current!=lyricFor || lyricText==null || !music.seekable()) return;
            int ms=lyricText.seekTime(offset,lyricDelay);
            if (ms>=0) music.seek(ms);
        }),FILL,0,1);
        if (tv) {
            remoteControl(lyrics);
            if (splitPlayer) loop(null,null,bigArt,previewList,lyrics);
        }
        makeTimingTools();
        // On wide screens the sleeve and metadata stay visible beside the queue or lyrics.
        LinearLayout meta=put(splitPlayer?sleeve:player,box(true),FILL,small?68:height<600?88:112);
        smallArt=put(meta,art(10),52,52);
        smallArt.setVisibility(GONE);
        smallArt.setContentDescription(s(R.string.cover));
        smallArt.setOnClickListener(v -> showLyrics(false));
        smallArt.setFocusable(true);
        LinearLayout labels=put(meta,box(false),0,FILL,1);
        labels.setFocusable(true);
        if (tv) remoteControl(labels);
        labels.setOnClickListener(v -> songInformation());
        songTitle=put(labels,line("",small?18:splitPlayer?24:26,TEXT,true),FILL,0,1.45f);
        songTitle.setGravity(Gravity.START|Gravity.BOTTOM);
        songTitle.setLetterSpacing(-.02f);
        songTitle.setAutoSizeTextTypeUniformWithConfiguration(small?15:18,small?19:26,1,android.util.TypedValue.COMPLEX_UNIT_SP);
        songArtist=put(labels,line("",small?13:16,0xffc2cedb,false),FILL,0,1);
        credits=put(labels,line("",13,DIM,false),FILL,0,.84f);
        details=put(labels,line("",small?11:12,MINT,false),FILL,0,.92f);
        details.setGravity(Gravity.START|Gravity.TOP);
        details.setAutoSizeTextTypeUniformWithConfiguration(10,small?11:13,1,android.util.TypedValue.COMPLEX_UNIT_SP);
        playerHeart=put(meta,icon(R.drawable.heart,s(R.string.star_song),() -> {}),48,48);
        pad(playerHeart,11,11);
        if (tv) {
            remoteControl(smallArt);
            loopRow(meta,null,null);
        }
        makeTransport(small);
        // A compact queue preview fits below the transport on tall portrait screens.
        if (!splitPlayer && height>=700) {
            gap(player,10);
            nextSong=put(player,button("",this::openQueue),FILL,48);
            nextSong.setGravity(Gravity.CENTER_VERTICAL);
            nextSong.setTextColor(DIM);
            nextSong.setCompoundDrawablesRelative(glyph(R.drawable.queue,MINT,18),null,
                    glyph(R.drawable.more,DIM,16),null);
            nextSong.setCompoundDrawablePadding(dp(10));
            paint(nextSong,0x16a5cadd,14);
            pad(nextSong,14,0);
        } else nextSong=null;
    }

    private void makeTimingTools() {
        lyricTools=put(lyricPanel,box(true),FILL,48);
        lyricTools.setBackground(shape(PANEL,14));
        earlier=put(lyricTools,button(s(R.string.earlier),() -> setDelay(lyricDelay-500)),0,48,1);
        offsetButton=put(lyricTools,button("",() -> setDelay(0)),0,48,1);
        offsetButton.setContentDescription(s(R.string.timing_reset));
        offsetButton.setTextColor(TEXT);
        later=put(lyricTools,button(s(R.string.later),() -> setDelay(lyricDelay+500)),0,48,1);
        for (TextView control:new TextView[]{earlier,offsetButton,later}) {
            pad(control,2,0);
            paint(control,Color.TRANSPARENT,12);
            control.setAutoSizeTextTypeUniformWithConfiguration(10,14,1,android.util.TypedValue.COMPLEX_UNIT_SP);
        }
        lyricTools.setVisibility(GONE);
        if (tv) loopRow(lyricTools,null,null);
    }

    private void makeTransport(boolean small) {
        LinearLayout stamps=put(player,box(true),FILL,small?42:48);
        elapsed=put(stamps,line("0:00",13,TEXT,false),WRAP,FILL);
        timeline=put(stamps,new SeekBar(this),0,FILL,1);
        total=put(stamps,line("",13,DIM,false),WRAP,FILL);
        elapsed.setFontFeatureSettings("tnum");
        total.setFontFeatureSettings("tnum");
        GradientDrawable thumb=shape(MINT,7);
        thumb.setSize(dp(14),dp(14));
        timeline.setThumb(thumb);
        timeline.setSplitTrack(false);
        timeline.setProgressDrawable(getDrawable(R.drawable.timeline));
        timeline.setThumbTintList(ColorStateList.valueOf(MINT));
        timeline.setProgressTintList(ColorStateList.valueOf(MINT));
        timeline.setProgressBackgroundTintList(ColorStateList.valueOf(0xff384656));
        timeline.setContentDescription(s(R.string.position));
        if (tv) remoteControl(timeline);
        timeline.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            private Item dragSong;
            @Override public void onStartTrackingTouch(SeekBar v) {
                dragging=true;
                dragSong=music==null?null:music.current;
            }
            @Override public void onProgressChanged(SeekBar v,int value,boolean byUser) {
                if (byUser) {
                    if (!dragging && music!=null) music.seek(value);
                    elapsed.setText(time(value));
                    if (lyricMode && dragSong==lyricFor) lyrics.update(value-lyricDelay);
                }
            }
            @Override public void onStopTrackingTouch(SeekBar v) {
                dragging=false;
                if (music!=null && dragSong!=null && music.current==dragSong) music.seek(v.getProgress());
                dragSong=null;
            }
        });
        int toggleSize=small?58:splitPlayer?82:76;
        int stepSize=small?50:splitPlayer?70:60;
        LinearLayout controls=put(player,box(true),FILL,toggleSize+(small?4:14));
        controls.setGravity(Gravity.CENTER);
        int inset=Math.max(0,(getResources().getConfiguration().screenWidthDp-620)/2);
        pad(controls,inset,0);
        int option=splitPlayer && !small?58:48;
        repeat=put(controls,icon(R.drawable.order,s(R.string.in_order),() -> {
            music.repeat=!music.repeat;
            updateRepeat();
        }),option,option);
        pad(repeat,12,12);
        put(controls,icon(R.drawable.prev,s(R.string.previous),() -> music.skip(-1)),0,stepSize,1);
        bigToggle=put(controls,icon(R.drawable.play,s(R.string.play),this::togglePlayback),toggleSize,toggleSize);
        pad(bigToggle,toggleSize/6,toggleSize/6);
        accent(bigToggle,toggleSize/2);
        bigToggle.setElevation(dp(6));
        bigToggle.setColorFilter(INK);
        put(controls,icon(R.drawable.next,s(R.string.next),() -> music.skip(1)),0,stepSize,1);
        lyricButton=put(controls,icon(R.drawable.lyrics,s(R.string.lyrics),this::toggleLyrics),option,option);
        pad(lyricButton,12,12);
        if (tv) loopRow(controls,null,null);
    }

    private void playerMenu(View anchor) {
        if (music==null || music.current==null || api==null) return;
        Item selected=music.current;
        PopupMenu menu=new PopupMenu(this,anchor);
        playlistActions(menu,selected);
        if (videoButton.getVisibility()!=VISIBLE) menu.getMenu().add(s(R.string.match_video)).setOnMenuItemClickListener(item -> {
            if (music!=null && music.current==selected) matchVideo(selected);
            return true;
        });
        if (!selected.artist.isEmpty()) menu.getMenu().add(s(R.string.find_artist)).setOnMenuItemClickListener(item -> {
            expand(false);
            artistInitial="";
            groupIndex=GROUPS.length-1;
                select(Section.ARTISTS,selected.artist);
            return true;
        });
        menu.getMenu().add(s(R.string.song_info)).setOnMenuItemClickListener(item -> {
            if (music!=null && music.current==selected) songInformation();
            return true;
        });
        if (lyricFor==selected && lyricText!=null && !lyricText.text.isEmpty()) {
            if (lyricText.synced()) menu.getMenu().add(s(R.string.timing))
                    .setCheckable(true).setChecked(lyricTools.getVisibility()==VISIBLE)
                    .setOnMenuItemClickListener(item -> {
                        if (music!=null && music.current==selected && selected==lyricFor && lyricText!=null) {
                            showLyrics(true);
                            lyricTools.setVisibility(item.isChecked()?GONE:VISIBLE);
                        }
                        return true;
                    });
            if (api.nativeAccess()) menu.getMenu().add(s(R.string.wrong_lyrics))
                    .setEnabled(!reporting.contains(selected.id)).setOnMenuItemClickListener(item -> {
                        if (lyricFor==selected) confirmReport();
                        return true;
                    });
        }
        menu.getMenu().add(s(R.string.language_picker)).setOnMenuItemClickListener(item -> {
            switchLibraryLanguage();
            return true;
        });
        menu.getMenu().add(s(R.string.stop_player)).setOnMenuItemClickListener(item -> {
            if (music!=null) music.end();
            return true;
        });
        menu.show();
    }
    private void songInformation() {
        if (music==null || music.current==null) return;
        Item item=music.current;
        StringBuilder lines=new StringBuilder(Words.title(item)).append("\n").append(Words.artist(item));
        if (!item.album.isEmpty()) lines.append("\n\n").append(s(R.string.album_credit,item.album));
        if (!item.albumArtist.isEmpty()) lines.append("\n").append(s(R.string.album_artist,item.albumArtist));
        if (!item.composer.isEmpty()) lines.append("\n").append(s(R.string.composer,item.composer));
        new AlertDialog.Builder(this).setTitle(s(R.string.song_info)).setMessage(lines.toString())
                .setPositiveButton(s(R.string.close),null).show();
    }
    private void updateRepeat() {
        repeat.setImageResource(music.repeat?R.drawable.repeat_one:R.drawable.order);
        repeat.setContentDescription(s(music.repeat?R.string.repeat_one:R.string.in_order));
        repeat.setColorFilter(music.repeat?MINT:DIM);
        repeat.setSelected(music.repeat);
        if (nextSong!=null) {
            int n=music.index()+1;
            List<Item> tracks=music.tracks();
            boolean showNext=!music.repeat && n<tracks.size();
            nextSong.setVisibility(showNext?VISIBLE:GONE);
            if (showNext) nextSong.setText(s(R.string.next)+"   ·   "+Words.title(tracks.get(n))
                    +"  —  "+Words.artist(tracks.get(n)));
        }
    }

    /** Bind just the visible queue positions. Long queues never allocate one title per song. */
    private final class QueueRows extends BaseAdapter {
        List<Item> tracks=Collections.emptyList();
        int index=-1;
        boolean sync() {
            List<Item> next=music.tracks();
            int at=music.index();
            if (index==at && tracks==next) return false;
            tracks=next;
            index=at;
            notifyDataSetChanged();
            return true;
        }
        @Override public int getCount() { return tracks.size(); }
        @Override public Item getItem(int n) { return tracks.get(n); }
        @Override public long getItemId(int n) { return n; }
        @Override public View getView(int n,View convert,ViewGroup parent) {
            QueueEntry entry=convert==null?new QueueEntry():(QueueEntry)convert;
            entry.bind(getItem(n),n,n==index);
            return entry;
        }
    }
    private final class QueueEntry extends LinearLayout {
        final TextView position,title,artist,length;
        QueueEntry() {
            super(MainActivity.this);
            boolean compact=getResources().getConfiguration().screenHeightDp<410;
            setGravity(Gravity.CENTER_VERTICAL);
            setLayoutParams(new AbsListView.LayoutParams(FILL,dp(compact?54:68)));
            position=put(this,line("",13,DIM,false),42,FILL);
            center(position);
            LinearLayout label=put(this,box(false),0,FILL,1);
            label.setPadding(0,0,dp(8),0);
            title=put(label,line("",compact?15:16,TEXT,true),FILL,WRAP);
            artist=put(label,line("",13,DIM,false),FILL,WRAP);
            length=put(this,line("",12,DIM,false),WRAP,FILL);
            length.setPadding(0,0,dp(12),0);
            length.setFontFeatureSettings("tnum");
        }
        void bind(Item song,int n,boolean current) {
            setBackground(current?shape(0xff163039,12):null);
            position.setText(current?"":String.valueOf(n+1));
            position.setCompoundDrawables(null,null,null,null);
            if (current) {
                position.setPadding(dp(10),0,0,0);
                lead(position,R.drawable.tracks,MINT,20);
            } else position.setPadding(0,0,0,0);
            title.setText(Words.title(song));
            title.setTextColor(current?MINT:TEXT);
            artist.setText(Words.artist(song));
            length.setText(song.duration>0?time(song.duration*1000):"");
        }
    }
    private ListView makeQueueList(QueueRows adapter,Dialog sheet) {
        ListView view=new ListView(this);
        if (tv) { view.setSelector(remoteFocus(view,false)); view.setDrawSelectorOnTop(true); }
        view.setDivider(null);
        view.setAdapter(adapter);
        view.setOnItemClickListener((parent,row,n,id) -> {
            if (music==null || music.current==null || n>=adapter.getCount()) return;
            List<Item> live=music.tracks();
            if (n>=live.size() || live.get(n)!=adapter.getItem(n)) return;
            if (sheet!=null) sheet.dismiss();
            lyricMode=automaticLyrics();
            music.go(n);
        });
        return view;
    }
    private void openQueue() {
        if (music==null || music.current==null || queueSheet!=null) return;
        Dialog sheet=new Dialog(this);
        queueSheet=sheet;
        sheet.requestWindowFeature(Window.FEATURE_NO_TITLE);
        LinearLayout pane=box(false);
        pane.setBackground(surface(0xff172634,0xff101923,dp(20),0xff2b3c4a));
        pad(pane,12,8);
        LinearLayout header=put(pane,box(true),FILL,54);
        TextView heading=put(header,line(s(R.string.queue_title,count(R.plurals.track_count,music.tracks().size())),18,TEXT,true),0,FILL,1);
        lead(heading,R.drawable.queue,MINT,22);
        pad(heading,10,0);
        put(header,icon(R.drawable.clear,s(R.string.close),sheet::dismiss),48,48);
        sheetRows=new QueueRows();
        sheetRows.sync();
        ListView view=put(pane,makeQueueList(sheetRows,sheet),FILL,0,1);
        sheet.setContentView(pane);
        sheet.setOnDismissListener(d -> { queueSheet=null; sheetRows=null; });
        Window window=sheet.getWindow();
        window.setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
        window.setGravity(Gravity.CENTER_HORIZONTAL|Gravity.BOTTOM);
        window.setDimAmount(.62f);
        sheet.show();
        int height=Math.min(Math.round(root.getHeight()*.78f),dp(80+68*Math.min(sheetRows.getCount(),9)));
        window.setLayout(Math.min(root.getWidth()-dp(16),dp(560)),height);
        view.setSelectionFromTop(music.index(),Math.min(dp(68),height/5));
        if (tv) view.requestFocus();
    }
    private void tintPlayer(Bitmap cover) {
        tintedCover=cover;
        int tint=0xff23414c;
        if (cover!=null && cover.getConfig()!=Bitmap.Config.HARDWARE) {
            int r=0,g=0,b=0;
            for(int y=0;y<6;y++) for (int x=0;x<6;x++) {
                int px=cover.getPixel(cover.getWidth()*(2*x+1)/12,cover.getHeight()*(2*y+1)/12);
                r+=Color.red(px); g+=Color.green(px); b+=Color.blue(px);
            }
            tint=Color.rgb(15+r/178,31+g/178,43+b/178);
        }
        player.setBackground(new Backdrop(tint,splitPlayer));
    }
    private void expand(boolean show) {
        boolean changed=show!=opened;
        opened=show;
        if (Build.VERSION.SDK_INT>=30) {
            WindowInsetsController bars=getWindow().getInsetsController();
            if (bars!=null) {
                bars.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
                if (show) bars.hide(WindowInsets.Type.systemBars()); else bars.show(WindowInsets.Type.systemBars());
            }
        } else {
            getWindow().getDecorView().setSystemUiVisibility(show
                    ? SYSTEM_UI_FLAG_IMMERSIVE_STICKY|SYSTEM_UI_FLAG_FULLSCREEN|SYSTEM_UI_FLAG_HIDE_NAVIGATION
                    : SYSTEM_UI_FLAG_VISIBLE);
        }
        player.setVisibility(show?VISIBLE:GONE);
        home.setVisibility(show?GONE:VISIBLE);
        if (show) {
            keyboardOff();
            if (tv) bigToggle.requestFocus();
            if (!tv && automaticLyrics() && !player.isLaidOut()) {
                player.setAlpha(.4f);
                player.animate().alpha(1f).setDuration(200).start();
            }
            showLyrics(lyricMode);
            progress();
        } else if (changed) {
            if (tv) focusSongs();
            scheduleCovers();
        }
    }
    private boolean lyricsAvailable() {
        return lyricText!=null && !lyricText.text.isEmpty();
    }
    private void toggleLyrics() {
        if (music==null || music.current==null || api==null) return;
        if (lyricFor==music.current && !lyricsAvailable() && !lyricFailed) {
            toast(s(api.reported(lyricFor.id)?R.string.lyrics_hidden:
                    lyricText==null?R.string.loading_lyrics:R.string.no_lyrics));
            return;
        }
        if (lyricFailed) lyricFor=null;
        showLyrics(!lyricMode || !lyricsAvailable());
    }
    private void updateStage() {
        if (music==null || music.current==null || api==null) return;
        boolean show=lyricMode && lyricsAvailable();
        boolean smallSleeve=show && !splitPlayer;
        ((View)artworkBox.getParent()).setVisibility(smallSleeve?GONE:VISIBLE);
        sideStage.setVisibility(splitPlayer || show?VISIBLE:GONE);
        if (splitPlayer) {
            queuePreview.setVisibility(show?GONE:VISIBLE);
            if (!show && previewRows.sync()) previewList.setSelectionFromTop(music.index(),0);
        }
        if (smallArt.getVisibility()!=(smallSleeve?VISIBLE:GONE)) {
            smallArt.setVisibility(smallSleeve?VISIBLE:GONE);
            ((View)songTitle.getParent()).setPadding(smallSleeve?dp(12):0,0,0,0);
        }
        if (!tv && show && lyricPanel.getVisibility()!=VISIBLE && automaticLyrics()) {
            lyricPanel.setAlpha(0f);
            lyricPanel.animate().alpha(1f).setDuration(220).start();
        }
        lyricPanel.setVisibility(show?VISIBLE:GONE);
        if (!show) lyricTools.setVisibility(GONE);
        lyricButton.setContentDescription(s(show?(splitPlayer?R.string.queue_preview:R.string.cover):R.string.lyrics));
        lyricButton.setSelected(show);
        lyricButton.setColorFilter(show?MINT:DIM);
        paint(lyricButton,show?0x207ce9cd:Color.TRANSPARENT,26);
        bigArt.setContentDescription(s(show?R.string.queue_preview:R.string.show_lyrics));
        Item song=music.current;
        String error=music.error();
        details.setTextColor(error.isEmpty()?MINT:ERR);
        String label=music.converted?s(R.string.converted):(song.format.isEmpty()?"":song.format+"  ·  ")+s(R.string.original);
        if (!error.isEmpty()) label=error;
        else if (music.buffering) label=s(music.recovering()?R.string.recovering:R.string.buffering);
        else if (lyricMode && !show && !music.converted && lyricFor==song) {
            int note=api.reported(song.id)?R.string.lyrics_hidden:lyricFailed?R.string.failed_lyrics:
                    lyricText==null?R.string.loading_lyrics:R.string.no_lyrics;
            label+= "   ·   "+s(note);
        }
        details.setText(label);
    }
    private void showLyrics(boolean show) {
        lyricMode=show;
        if (music==null || music.current==null || api==null) return;
        Item song=music.current;
        if (!show || lyricFor==song) {
            if (show && lyrics.getTag()!=song) displayLyrics();
            else updateStage();
            return;
        }
        lyricFor=song;
        lyricText=null;
        lyricFailed=false;
        displayLyrics();
        int request=++lyricId;
        Library server=api;
        requests.execute(() -> {
            if (request!=lyricId || server!=api) return;
            Lyrics loaded=null;
            try { loaded=server.lyrics(song); } catch(Exception ignored) {}
            Lyrics result=loaded;
            post(() -> {
                if (request!=lyricId || server!=api || music==null || music.current!=song) return;
                lyricText=result;
                lyricFailed=result==null;
                displayLyrics();
            });
        });
    }
    private void setDelay(int ms) {
        lyricDelay=Math.max(-30000,Math.min(30000,ms));
        offsetButton.setText(String.format(Locale.ROOT,"%+.1fs",lyricDelay/1000.0));
        earlier.setEnabled(lyricDelay>-30000);
        later.setEnabled(lyricDelay<30000);
        progress();
    }
    private void confirmReport() {
        Item song=lyricFor;
        Library server=api;
        if (song==null || server==null || !server.nativeAccess() || server.reported(song.id)) return;
        new AlertDialog.Builder(this).setTitle(s(R.string.wrong_lyrics))
                .setMessage(s(R.string.report_prompt,Words.title(song)))
                .setNegativeButton(s(R.string.cancel),null)
                .setPositiveButton(s(R.string.report_send),(dialog,which) -> {
                    if (api!=server || music==null || music.current!=song || lyricFor!=song ||
                            !server.nativeAccess() || !reporting.add(song.id)) return;
                    requests.execute(() -> {
                        String result;
                        try { result=s(server.reportLyrics(song.id)?R.string.reported_library:R.string.reported_personal); }
                        catch (Exception e) { result=problem(e); }
                        String message=result;
                        post(() -> {
                            if (api!=server) return;
                            reporting.remove(song.id);
                            updateGenre();
                            if (lyricFor!=null && lyricFor.id.equals(song.id)) displayLyrics();
                            toast(message);
                        });
                    });
                }).show();
    }
    private void displayLyrics() {
        lyrics.setTag(lyricFor);
        boolean hidden=lyricFor!=null && api.reported(lyricFor.id);
        if (hidden) lyricText=null;
        lyrics.display(lyricText);
        updateStage();
        if (lyricText!=null && lyricText.synced()) setDelay(lyricDelay); else progress();
    }
    private void refresh() {
        if (api==null || music==null || home==null || (tv && !active)) return;
        if (video!=null && music.requested()) video.dismiss();
        Item song=music.current;
        if (lyricFor!=null && lyricFor!=song) {
            lyricId++;
            lyricFor=null;
            lyricDelay=0;
            lyricText=null;
            lyricTools.setVisibility(GONE);
            lyricFailed=false;
            lyrics.setTag(null);
            lyrics.display(null);
        }
        // A buffering, artwork or play-state callback must not rebuild the list.
        for (int i=0;i<list.getChildCount();i++) {
            View row=list.getChildAt(i);
            int index=list.getFirstVisiblePosition()+i;
            if (row instanceof Row && index>=0 && index<items.size() && ((Row)row).boundItem==items.get(index))
                ((Row)row).show(items.get(index),index);
        }
        mini.setVisibility(song==null?GONE:VISIBLE);
        Library.Bookmark mark=api.bookmark;
        resumeCard.setVisibility(song==null && mark!=null?VISIBLE:GONE);
        if (mark!=null && song==null) {
            resumeCard.setEnabled(!resuming);
            String label=mark.title.isEmpty()?s(R.string.untitled):mark.title;
            resumeCard.setText(resuming?s(R.string.loading):s(R.string.resume_song,label)+
                    (mark.position>0?"    "+time(mark.position):""));
        }
        if (song==null) {
            displayedSong=null;
            if (queueSheet!=null) queueSheet.dismiss();
            expand(false);
            return;
        }
        if (sheetRows!=null) sheetRows.sync();
        favoriteButton(playerHeart,song);
        queue.setText(s(R.string.queue_status,music.number()));
        miniTitle.setText(Words.title(song));
        songTitle.setText(Words.title(song));
        songArtist.setText(Words.artist(song)+(song.album.isEmpty()?"":"  ·  "+song.album));
        String extra=song.composer.isEmpty()?"":s(R.string.composer,song.composer);
        if (!song.albumArtist.isEmpty() && !song.albumArtist.equals(song.artist))
            extra+=(extra.isEmpty()?"":"    ")+s(R.string.album_artist,song.albumArtist);
        credits.setText(extra);
        credits.setVisibility(extra.isEmpty() || getResources().getConfiguration().screenHeightDp<600?GONE:VISIBLE);
        String error=music.error();
        String status=error.isEmpty() ? (music.buffering?s(music.recovering()?R.string.recovering:R.string.buffering):Words.artist(song)) : error;
        miniArtist.setText(status);
        Bitmap art=music.artwork!=null ? music.artwork : cache.get(song.art);
        if (art!=tintedCover || song!=displayedSong) {
            displayedSong=song;
            if (art!=tintedCover) tintPlayer(art);
            for (ImageView image : new ImageView[]{bigArt,miniArt,smallArt}) {
                if (art==null) image.setImageDrawable(placeholder(song));
                else image.setImageBitmap(art);
            }
        }
        for (ImageButton button : new ImageButton[]{miniToggle,bigToggle}) {
            button.setImageResource(music.requested()?R.drawable.pause:R.drawable.play);
            button.setContentDescription(s(music.loginRequired()?R.string.sign_in_again:
                    music.requested()?R.string.pause:R.string.play));
        }
        updateRepeat();
        if (opened) showLyrics(lyricMode);
        progress();
    }
    private static String time(int ms) {
        int seconds=Math.max(0,ms/1000);
        return (seconds/60)+(seconds%60<10?":0":":")+(seconds%60);
    }
    private void progress() {
        if (music==null || music.current==null || dragging || timeline==null) return;
        int duration=music.duration(), current=music.position();
        miniProgress.setMax(Math.max(1,duration));
        miniProgress.setProgress(current);
        if (!opened) return;
        timeline.setEnabled(music.seekable() && duration>0);
        timeline.setMax(Math.max(1,duration));
        timeline.setProgress(current);
        String now=time(current),end=time(duration);
        if (!now.contentEquals(elapsed.getText())) elapsed.setText(now);
        if (!end.contentEquals(total.getText())) total.setText(end);
        if (lyricMode) lyrics.update(current-lyricDelay);
    }
    private final Runnable clock=new Runnable() {
        @Override public void run() {
            if (active) { progress(); ui.postDelayed(this,opened && lyricMode && lyricText!=null && lyricText.synced()?240:600); }
        }
    };
}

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
    private final ExecutorService images = Executors.newFixedThreadPool(3);
    private final LruCache<String,Bitmap> cache = new LruCache<String,Bitmap>(8*1024*1024) {
        @Override protected int sizeOf(String key,Bitmap value) { return value.getByteCount(); }
    };
    private final ArrayList<Item> items = new ArrayList<>();
    private PlaybackService music;
    private volatile Library api;
    private boolean bound, opened, lyricMode, dragging, active;
    private int pageId, nextOffset;
    private volatile int lyricId;
    private boolean loading, hasMore, showStudio, resuming;
    private final Set<String> updating=new HashSet<>();
    private int resumeTicket;
    private long studioOpened;
    private ImageButton playerHeart,playList;
    private TextView resumeCard, orderLabel;
    private Exception pageFailure;
    private Lyrics lyricText;
    private boolean lyricFailed;
    private Item lyricFor;
    private String query="", genreId="", genreName="";
    private TextView genreButton,earlier,later,offsetButton,reportButton;
    private LinearLayout lyricPanel,lyricTools;
    private int lyricDelay;
    private final Set<String> reporting=new HashSet<>();
    private Section section=Section.TRACKS;
    private FrameLayout root, artworkBox;
    private LinearLayout home, player, mini, tabs;
    private TextView hint, footer, miniTitle, miniArtist, songTitle, songArtist, details, elapsed, total, queue,
            credits, lyricButton, repeat;
    private LyricPane lyrics;
    private ImageButton miniToggle, bigToggle, clearSearch;
    private ProgressBar miniProgress;
    private ImageView miniArt, bigArt;
    private SeekBar timeline;
    private Bitmap tintedCover;
    private EditText search;
    private ListView list;
    private Rows rows;

    private final ServiceConnection binding = new ServiceConnection() {
        @Override public void onServiceConnected(ComponentName name, IBinder service) {
            music = ((PlaybackService.Local)service).get();
            music.onChange = MainActivity.this::refresh;
            if (music.library != null) { library(music.library); return; }
            requests.execute(() -> {
                Library saved = Vault.load(getApplicationContext());
                post(() -> {
                    if (music == null) return;
                    if (music.library!=null) library(music.library);
                    else if (saved == null) login(); else library(saved);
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
            opened = saved.getBoolean("open");
            lyricMode = saved.getBoolean("lyrics");
        }
        waiting(s(R.string.opening));
        bound = bindService(new Intent(this,PlaybackService.class),binding,BIND_AUTO_CREATE);
        if (!bound) waiting(s(R.string.player_start_failed));
    }
    @Override protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        out.putString("section",section.name());
        out.putString("query",query);
        out.putString("genreId",genreId);
        out.putString("genreName",genreName);

        out.putBoolean("open",opened);
        out.putBoolean("lyrics",lyricMode);
    }
    @Override public void onStart() {
        super.onStart();
        active = true;
        clock.run();
    }
    @Override public void onStop() {
        active = false;
        ui.removeCallbacks(clock);
        super.onStop();
    }
    @Override public void onDestroy() {
        if (music != null) music.onChange = null;
        if (bound) unbindService(binding);
        ui.removeCallbacksAndMessages(null);
        requests.shutdownNow();
        images.shutdownNow();
        super.onDestroy();
    }
    @Override public void onBackPressed() { back(); }
    private void back() {
        if (opened && api!=null) expand(false);

        else if (api!=null && section==Section.TRACKS && !query.isEmpty()) select(Section.TRACKS,"");
        else finish();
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
        t.setTextColor(AMBER);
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
        if (api==null || music==null) return;
        String draft=search.getText().toString();
        int first=list.getFirstVisiblePosition();
        int top=list.getChildCount()==0?0:list.getChildAt(0).getTop();
        int lyricOffset=lyrics.getScrollY();
        toggleLanguage();
        // Keep the service, the selected tab, loaded pages and any in-flight requests.
        library(api,true);
        search.setText(draft);
        search.setSelection(search.length());
        music.refreshLanguage();
        if (!items.isEmpty() && first>=0) list.setSelectionFromTop(first,top);
        if (lyricMode && opened) lyrics.post(() -> lyrics.scrollTo(0,lyricOffset));
    }
    private void login() {
        CarBrowserService.setEnabled(this,false);
        login(BuildOptions.DEFAULT_SERVER,"","",true);
    }
    private void login(String address,String account,CharSequence draft,boolean keep) {
        opened = lyricMode = false;
        genreId=genreName="";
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
        FrameLayout head=put(column,new FrameLayout(this),FILL,124);
        head.setBackground(new Horizon());
        ImageView logo = new ImageView(this);
        logo.setImageResource(R.drawable.logo);
        head.addView(logo,new FrameLayout.LayoutParams(dp(92),dp(92),Gravity.CENTER));
        center(put(column,text(s(R.string.app_name),30,TEXT,true),FILL,WRAP));
        gap(column,4);
        center(put(column,text(s(R.string.welcome),15,DIM,false),FILL,WRAP));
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
        EditText password = entry(s(R.string.password),InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD);
        passwordRow.addView(password);
        password.setPadding(dp(15),0,dp(54),0);
        lead(password,R.drawable.lock,DIM,19);
        password.setAutofillHints(AUTOFILL_HINT_PASSWORD);
        password.setSaveEnabled(false);
        password.setText(draft);
        password.setImeOptions(EditorInfo.IME_ACTION_DONE|EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING);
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
        CheckBox remember=put(column,new CheckBox(this),FILL,48);
        remember.setChecked(keep);
        remember.setText(" "+s(R.string.remember));
        TextView language=languageButton(false,() -> {
            toggleLanguage();
            if (music!=null) music.refreshLanguage();
            login(host.getText().toString(),name.getText().toString(),new StringBuilder(password.getText()),remember.isChecked());
            password.getText().clear();
        });
        head.addView(language,new FrameLayout.LayoutParams(dp(85),dp(44),Gravity.END|Gravity.TOP));
        remember.setTextSize(14);
        remember.setTextColor(DIM);
        TextView message = put(column,text("",13,ERR,false),FILL,WRAP);
        message.setVisibility(GONE);
        message.setAccessibilityLiveRegion(ACCESSIBILITY_LIVE_REGION_POLITE);
        message.setPadding(0,0,0,dp(10));
        TextView submit = put(column,line(s(R.string.sign_in),16,INK,true),FILL,54);
        center(submit);
        accent(submit,17);
        submit.setFocusable(true);
        submit.setOnClickListener(v -> {
            if (!submit.isEnabled()) return;
            keyboardOff();
            String base = host.getText().toString().trim(), user = name.getText().toString().trim();
            String secret = password.getText().toString();
            if (reveal.isSelected()) reveal.performClick();
            message.setVisibility(GONE);
            for (View field:new View[]{host,name,password,reveal,remember,submit,language}) field.setEnabled(false);
            submit.setText(s(R.string.connecting));
            requests.execute(() -> {
                try {
                    Library loggedIn = Library.login(base,user,secret);
                    post(() -> {
                        if (music == null) return;
                        password.setText("");
                        if (remember.isChecked()) {
                            try { Vault.save(this,loggedIn); }
                            catch (Exception e) { Vault.clear(this); toast(s(R.string.no_storage)); }
                        } else Vault.clear(this);
                        library(loggedIn);
                    });
                } catch (Exception ex) {
                    post(() -> {
                        message.setText(problem(ex));
                        message.setVisibility(VISIBLE);
                        submit.setText(s(R.string.sign_in));
                        for (View field:new View[]{host,name,password,reveal,remember,submit,language}) field.setEnabled(true);
                    });
                }
            });
        });
        password.setOnEditorActionListener((v,action,event) -> { submit.performClick(); return true; });
        gap(column,16);
        TextView note = put(column,text("",13,DIM,false),FILL,WRAP);
        note.setLineSpacing(dp(3),1);
        center(note);
        host.addTextChangedListener(new OnTextChange() {
            @Override public void afterTextChanged(Editable value) { securityNote(note,value.toString()); }
        });
        securityNote(note,host.getText().toString());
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
                .setNegativeButton(s(R.string.cancel),null).setPositiveButton(s(R.string.logout),(d,i) -> {
                    pageId++; lyricId++;
                    api.close();
                    api = null;
                    music.end();
                    music.setLibrary(null);
                    music.repeat = false;
                    Vault.clear(this);
                    cache.evictAll();
                    section = Section.TRACKS;
                    query = "";
                    updating.clear();
                    showStudio=resuming=false;
                    resumeTicket++;
                    lyricFor = null;
                    lyricFailed = false;
                    pageFailure = null;
                    lyricText = null;
                    items.clear();
                    home = player = null;
                    tintedCover = null;
                    login();
                }).show();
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
        try { startActivity(new Intent(Intent.ACTION_VIEW,Uri.parse(api.base+"/app/#/studio"))
                .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP)
                .putExtra(android.provider.Browser.EXTRA_APPLICATION_ID,getPackageName())); }
        catch (ActivityNotFoundException e) { toast(s(R.string.no_browser)); }
    }
    private void menu(View anchor) {
        PopupMenu popup = new PopupMenu(this,anchor);
        if (showStudio && api.nativeAccess()) popup.getMenu().add(0,6,0,s(R.string.studio)).setContentDescription(s(R.string.open_studio));
        popup.getMenu().add(0,1,0,s(R.string.reload));
        if (music.current!=null) popup.getMenu().add(0,2,1,s(R.string.stop_player));
        popup.getMenu().add(0,4,2,s(R.string.language_picker));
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
            }
            return true;
        });
        popup.show();
    }
    private void library(Library server) { library(server,false); }
    private void library(Library server,boolean keepPage) {
        api = server;
        music.setLibrary(api);
        root.removeAllViews();
        home = box(false);
        home.setBackground(new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,
                new int[]{0xff0d2230,BG,BG}));
        boolean compact=getResources().getConfiguration().screenHeightDp<480;
        boolean broad=getResources().getConfiguration().screenWidthDp>=640;
        home.setPadding(dp(16),dp(compact?0:6),dp(16),dp(8));
        root.addView(home);
        LinearLayout header = put(home,box(true),FILL,compact?48:60);
        ImageView mark = put(header,new ImageView(this),45,45);
        mark.setImageResource(R.drawable.logo);
        boolean wideHeader=getResources().getConfiguration().screenWidthDp>=410;
        LinearLayout identity=put(header,box(false),broad?160:0,FILL,broad?0:1);
        identity.setPadding(dp(6),0,0,0);
        TextView brand=put(identity,line(wideHeader?s(R.string.app_name):"Sunrain",19,TEXT,true),FILL,WRAP);
        brand.setAutoSizeTextTypeUniformWithConfiguration(13,19,1,android.util.TypedValue.COMPLEX_UNIT_SP);
        orderLabel=compact?null:put(identity,line(s(R.string.by_title),12,MINT,false),FILL,WRAP);
        LinearLayout bar=box(true);
        if (broad) put(header,bar,0,48,1);
        put(header,languageButton(true,this::switchLibraryLanguage),48,48);
        showStudio=false;
        if (server.nativeAccess()) requests.execute(() -> {
            try {
                boolean verified=server.currentAdmin();
                post(() -> {
                    if (api==server && header.getParent()==home) showStudio=verified;
                });
            } catch (Exception ignored) { /* Hide the entry on an unverified session. */ }
        });
        ImageButton settings = put(header,icon(R.drawable.more,s(R.string.more_options),() -> {}),48,48);
        settings.setOnClickListener(this::menu);
        gap(home,compact?0:8);
        if (!broad) put(home,bar,FILL,48);
        bar.setBackground(surface(0xff122c3b,PANEL,dp(16),0xff294151));
        genreButton=put(bar,button("",this::pickGenre),Words.english()?94:85,FILL);
        genreButton.setAutoSizeTextTypeUniformWithConfiguration(11,14,1,android.util.TypedValue.COMPLEX_UNIT_SP);
        genreButton.setCompoundDrawablesRelative(null,null,glyph(R.drawable.down,MINT,14),null);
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
            if (section==Section.TRACKS && !query.isEmpty()) select(Section.TRACKS,"");
        }),42,46);
        pad(clearSearch,11,11);
        clearSearch.setColorFilter(DIM);
        clearSearch.setVisibility(GONE);
        search.addTextChangedListener(new OnTextChange() {
            @Override public void afterTextChanged(Editable value) {
                clearSearch.setVisibility(value.length()==0?GONE:VISIBLE);
                ui.removeCallbacks(typeAhead);
                if (search.hasFocus()) ui.postDelayed(typeAhead,420);
            }
        });
        ImageButton searchButton=put(bar,icon(R.drawable.search,s(R.string.search),this::search),48,FILL);
        searchButton.setColorFilter(MINT);
        pad(searchButton,12,12);
        gap(home,compact?4:13);
        LinearLayout actions=put(home,box(true),FILL,broad?54:48);
        tabs=put(actions,box(true),0,FILL,1);
        paint(tabs,0x78122c3b,18);
        String[] titles={s(R.string.songs),s(R.string.favorites),s(R.string.shuffle)};
        for (int i=0;i<titles.length;i++) {
            Section tab=Section.values()[i];
            TextView switcher=put(tabs,button(titles[i],() -> select(tab,"",tab==Section.RANDOM)),0,FILL,1);
            pad(switcher,4,0);
            switcher.setAutoSizeTextTypeUniformWithConfiguration(10,broad?17:14,1,android.util.TypedValue.COMPLEX_UNIT_SP);
        }
        put(actions,new Space(this),9,1);
        int size=broad?54:48;
        playList=put(actions,icon(R.drawable.play,s(R.string.play_list),() -> playAt(0)),size,size);
        accent(playList,size/2);
        playList.setColorFilter(INK);
        gap(home,compact?3:8);
        hint = put(home,text("",15,DIM,false),FILL,0,1);
        hint.setGravity(Gravity.CENTER);
        hint.setOnClickListener(v -> select(section,query));
        list = put(home,new ListView(this),FILL,0,1);
        list.setDivider(null);
        list.setVerticalScrollBarEnabled(false);
        list.setSelector(new ColorDrawable(Color.TRANSPARENT));
        footer = button(s(R.string.load_more),() -> load(true));
        // ListView may mirror its adapter's enabled state to the footer row during layout.
        // Keep the action inside a separate row so only load() can enable the button.
        FrameLayout footerRow = new FrameLayout(this);
        footerRow.setLayoutParams(new AbsListView.LayoutParams(FILL,dp(52)));
        footerRow.addView(footer,new FrameLayout.LayoutParams(FILL,FILL));
        list.addFooterView(footerRow,null,true);
        rows = new Rows();
        list.setAdapter(rows);
        list.setOnScrollListener(new AbsListView.OnScrollListener() {
            @Override public void onScrollStateChanged(AbsListView view,int state) {}
            @Override public void onScroll(AbsListView view,int first,int visible,int total) {
                if (view==list && first>0 && first+visible>=total-4 && hasMore && !loading && pageFailure==null)
                    ui.post(() -> {
                        if (view==list && !loading && hasMore && pageFailure==null && active &&
                                list.getLastVisiblePosition()>=items.size()-4) load(true);
                    });
            }
        });
        resumeCard=put(home,button("",this::resumeSaved),FILL,58);
        resumeCard.setGravity(Gravity.CENTER_VERTICAL);
        resumeCard.setPadding(dp(14),0,dp(14),0);
        lead(resumeCard,R.drawable.play,MINT,23);
        resumeCard.setBackground(surface(0xff19434a,0xff122c3d,dp(19),0xff396269));
        makeMini();
        makePlayer();
        if (keepPage) {
            displaySection(section,query);
            renderPage();
        } else select(section,query);
        refresh();
        expand(opened && music.current!=null);
    }
    private void updateGenre() {
        boolean allowed=api!=null && api.nativeAccess();
        if (!allowed && reportButton!=null) {
            reportButton.setVisibility(GONE);
            if (lyricText==null || !lyricText.synced()) lyricTools.setVisibility(GONE);
        }
        genreButton.setVisibility(allowed?VISIBLE:GONE);
        String label=genreId.isEmpty()?s(R.string.genres):genreName;
        genreButton.setText(label);
        genreButton.setContentDescription(genreId.isEmpty()?label:s(R.string.genres)+" · "+label);
        paint(genreButton,genreId.isEmpty()?PANEL:0xff17464a,15);
    }
    private void pickGenre() {
        if (api==null || !api.nativeAccess()) return;
        keyboardOff();
        ui.removeCallbacks(typeAhead);
        Library server=api;
        TextView button=genreButton;
        button.setEnabled(false);
        button.setText(s(R.string.loading));
        requests.execute(() -> {
            try {
                List<Library.Genre> genres=server.genres();
                post(() -> {
                    if (api!=server || button!=genreButton) return;
                    button.setEnabled(true);
                    updateGenre();
                    if (!active || opened || !server.nativeAccess()) return;
                    int selected=0;
                    String[] labels=new String[genres.size()+1];
                    labels[0]=s(R.string.all_genres);
                    for (int i=0;i<genres.size();i++) {
                        Library.Genre row=genres.get(i);
                        labels[i+1]=row.name+"    "+row.count;
                        if (row.id.equals(genreId)) selected=i+1;
                    }
                    new AlertDialog.Builder(this).setTitle(s(R.string.genres))
                        .setSingleChoiceItems(labels,selected,(dialog,i) -> {
                            dialog.dismiss();
                            if (server!=api) return;
                            genreId=i==0?"":genres.get(i-1).id;
                            genreName=i==0?"":genres.get(i-1).name;
                            select(Section.TRACKS,search.getText().toString().trim());
                        }).setNegativeButton(s(R.string.cancel),null).show();
                });
            } catch (Exception e) {
                post(() -> {
                    if (api!=server || button!=genreButton) return;
                    button.setEnabled(true);
                    updateGenre();
                    toast(problem(e));
                    if (!server.nativeAccess() && !genreId.isEmpty()) select(Section.TRACKS,query);
                });
            }
        });
    }
    private final Runnable typeAhead=() -> {
        if (search==null || api==null || !active || opened || !search.hasFocus()) return;
        String term=search.getText().toString().trim();
        if (section==Section.TRACKS && term.equals(query)) return;
        section=Section.TRACKS;
        query=term;
        highlightTab(section);
        items.clear();
        load(false);
    };
    private void search() {
        ui.removeCallbacks(typeAhead);
        String term=search.getText().toString().trim();
        if (section==Section.TRACKS && query.equals(term) && pageFailure==null) {
            keyboardOff(); search.clearFocus(); return;
        }
        select(Section.TRACKS,term);
    }
    private void select(Section tab,String value) { select(tab,value,false); }
    private void select(Section tab,String value,boolean autoPlay) {
        section=tab;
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
        search.setText(tab==Section.TRACKS?value:"");
        highlightTab(tab);
    }
    private void highlightTab(Section tab) {
        updateGenre();
        if (orderLabel!=null) orderLabel.setText(s(tab==Section.RANDOM?R.string.shuffle:R.string.by_title));
        for (int i=0;i<tabs.getChildCount();i++) {
            TextView t=(TextView)tabs.getChildAt(i);
            boolean checked=i==tab.ordinal();
            paint(t,checked?0xff19444b:Color.TRANSPARENT,16);
            t.setTextColor(checked?MINT:DIM);
            if (getResources().getConfiguration().screenWidthDp>=(Words.english()?420:350) &&
                    getResources().getConfiguration().fontScale<=1.15f) {
                int[] icons={R.drawable.tracks,R.drawable.heart,R.drawable.shuffle};
                lead(t,icons[i],checked?MINT:DIM,18);
                t.setCompoundDrawablePadding(dp(5));
            }
            t.setSelected(checked);
        }
    }
    private void renderPage() {
        boolean empty=items.isEmpty();
        playList.setEnabled(!empty);
        playList.setAlpha(empty?0.42f:1f);
        list.setVisibility(empty?GONE:VISIBLE);
        hint.setVisibility(empty?VISIBLE:GONE);
        if (empty) {
            hint.setEnabled(!loading);
            if (loading) hint.setText(s(R.string.loading_library));
            else if (pageFailure!=null) hint.setText(problem(pageFailure)+"\n"+s(R.string.retry));
            else hint.setText(s(section==Section.FAVORITES?R.string.empty_favorites:
                    query.isEmpty()?R.string.empty_library:R.string.no_results));
        } else {
            boolean actionable=!loading && (hasMore || pageFailure!=null);
            footer.setEnabled(actionable);
            footer.setText(loading?s(R.string.loading):pageFailure!=null?s(R.string.failed_more):
                    hasMore?s(R.string.load_more):count(R.plurals.item_count,items.size()));
            footer.setTextColor(actionable?MINT:DIM);
        }
        rows.notifyDataSetChanged();
    }
    private void load(boolean more) { load(more,false); }
    private void load(boolean more,boolean autoPlay) {
        int ticket=++pageId, start=more?nextOffset:0, previousSize=items.size();
        Library server = api;
        Section tab = section;
        String term=query, filter=genreId;
        loading=true;
        pageFailure=null;
        renderPage();
        requests.execute(() -> {
            try {
                List<Item> batch=server.browse(tab,term,start,filter);
                post(() -> {
                    if (ticket!=pageId || api!=server) return;
                    if (more) {
                        Set<String> have=new HashSet<>();
                        for (Item row:items) have.add(row.id);
                        for (Item row:batch) if (have.add(row.id)) items.add(row);
                    } else items.addAll(batch);
                    loading=false;
                    updateGenre();
                    nextOffset=start+batch.size();
                    hasMore=tab==Section.TRACKS && batch.size()==Library.PAGE && items.size()>previousSize;
                    renderPage();
                    if (!more) list.setSelection(0);
                    if (autoPlay && active && !items.isEmpty()) playAt(0);
                });
            } catch(Exception e) {
                post(() -> {
                    if (ticket!=pageId || api!=server) return;
                    loading=false;
                    if (e instanceof Library.Error && ((Library.Error)e).issue==Library.Issue.REFRESH) {
                        toast(problem(e));
                        select(tab,term);
                        return;
                    }
                    pageFailure=e;
                    renderPage();
                });
            }
        });
    }

    private void playAt(int index) {
        if (music==null || api==null || index<0 || index>=items.size()) return;
        keyboardOff();
        resumeTicket++;
        resuming=false;
        Item item=items.get(index);
        if (item==music.current) {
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
                    if (section==Section.FAVORITES) {
                        if (!add) {
                            items.removeIf(row -> row.id.equals(song.id));
                            renderPage();
                        } else select(Section.FAVORITES,"");
                    }
                    if (music.browser!=null) music.browser.refresh();
                }
                refresh();
            });
        });
    }
    private final class Row extends LinearLayout {
        final ImageView picture;
        final TextView title, artist, time;
        final ImageButton heart;
        volatile String thumbKey;
        Row() {
            super(MainActivity.this);
            setOrientation(HORIZONTAL);
            setGravity(Gravity.CENTER_VERTICAL);
            boolean wide=getResources().getConfiguration().screenWidthDp>=640;
            setLayoutParams(new AbsListView.LayoutParams(FILL,dp(wide?82:72)));
            setPadding(dp(6),0,0,0);
            picture=put(this,art(12),wide?60:50,wide?60:50);
            LinearLayout labels=put(this,box(false),0,FILL,1);
            pad(labels,12,0);
            title=put(labels,line("",wide?19:16,TEXT,true),FILL,WRAP);
            gap(labels,3);
            artist=put(labels,line("",wide?15:13,DIM,false),FILL,WRAP);
            time = put(this,line("",12,DIM,false),WRAP,FILL);
            heart=put(this,icon(R.drawable.heart,s(R.string.star_song),() -> {}),wide?58:48,wide?58:48);
            pad(heart,wide?15:13,wide?15:13);
        }
        void show(Item song,int index) {
            boolean current=music!=null && music.current!=null && music.current.id.equals(song.id);
            paint(this,current?0xff12343d:Color.TRANSPARENT,17);
            title.setTextColor(current?MINT:TEXT);
            title.setCompoundDrawablesRelative(null,null,null,null);
            if (current) lead(title,R.drawable.tracks,AMBER,16);
            title.setText(Words.title(song));
            artist.setText(Words.artist(song)+(song.album.isEmpty()?"":"  ·  "+song.album));
            time.setText(song.duration>0?time(song.duration*1000):"");
            time.setTextColor(current?AMBER:DIM);
            time.setFontFeatureSettings("tnum");
            favoriteButton(heart,song);
            thumbnail(this,song);
            setOnClickListener(v -> {
                if (index<items.size() && items.get(index)==song) playAt(index);
            });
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
        if (cached!=null) { view.setImageBitmap(cached); return; }
        view.setImageDrawable(placeholder(item));
        if (item.art.isEmpty()) return;
        Library server=api;
        images.execute(() -> {
            try {
                if (!key.equals(row.thumbKey) || server!=api || Thread.currentThread().isInterrupted()) return;
                Bitmap b=cache.get(key);
                if (b==null) b=server.cover(item,144);
                Bitmap image=b;
                if (image!=null) post(() -> {
                    if (server==api) {
                        cache.put(key,image);
                        if (key.equals(row.thumbKey)) view.setImageBitmap(image);
                    }
                });
            } catch(Exception ignored) {}
        });
    }
    private Drawable placeholder(Item item) {
        return new Landscape(item.artist+"|"+(item.album.isEmpty()?item.title:item.album));
    }
    private void makeMini() {
        mini=put(home,box(false),FILL,76);
        mini.setBackground(new RippleDrawable(ColorStateList.valueOf(0x2672e4cf),
                surface(0xff19434a,0xff122c3d,dp(21),0xff396269),shape(Color.WHITE,21)));
        mini.setElevation(dp(5));
        mini.setClipToOutline(true);
        LinearLayout row=put(mini,box(true),FILL,0,1);
        pad(row,10,0);
        mini.setFocusable(true);
        mini.setOnClickListener(v -> expand(true));
        mini.setContentDescription(s(R.string.open_player));
        miniArt=put(row,art(13),52,52);
        LinearLayout labels=put(row,box(false),0,FILL,1);
        pad(labels,10,0);
        miniTitle=put(labels,line("",15,TEXT,true),FILL,WRAP);
        gap(labels,2);
        miniArtist=put(labels,line("",13,DIM,false),FILL,WRAP);
        miniToggle=put(row,icon(R.drawable.play,s(R.string.play),() -> music.toggle()),46,46);
        miniToggle.setColorFilter(INK);
        accent(miniToggle,24);
        put(row,icon(R.drawable.next,s(R.string.next),() -> music.skip(1)),48,48);
        miniProgress=put(mini,new ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal),FILL,3);
        miniProgress.setProgressTintList(ColorStateList.valueOf(MINT));
        miniProgress.setProgressBackgroundTintList(ColorStateList.valueOf(0x30000000));
    }
    private void makePlayer() {
        player=box(false);
        tintPlayer(null);
        int height=getResources().getConfiguration().screenHeightDp;
        boolean wide=getResources().getConfiguration().orientation==
                android.content.res.Configuration.ORIENTATION_LANDSCAPE;
        boolean small=height<400;
        int edge=wide?16:20;
        player.setPadding(dp(edge),dp(small?0:6),dp(edge),dp(small?4:12));
        root.addView(player);
        LinearLayout top=put(player,box(true),FILL,wide && !small?58:48);
        put(top,icon(R.drawable.down,s(R.string.collapse),() -> expand(false)),48,48);
        LinearLayout title=put(top,box(true),0,FILL,1);
        title.setGravity(Gravity.CENTER);
        queue=put(title,button("",this::openQueue),WRAP,46);
        queue.setTextColor(TEXT);
        queue.setAutoSizeTextTypeUniformWithConfiguration(10,14,1,android.util.TypedValue.COMPLEX_UNIT_SP);
        lead(queue,R.drawable.queue,MINT,19);
        paint(queue,Color.TRANSPARENT,18);
        playerHeart=put(top,icon(R.drawable.heart,s(R.string.star_song),() -> {}),48,48);
        pad(playerHeart,12,12);
        if (getResources().getConfiguration().screenWidthDp>=370)
            put(top,languageButton(true,this::switchLibraryLanguage),46,46);
        put(top,icon(R.drawable.stop,s(R.string.stop_player),() -> music.end()),48,48);
        LinearLayout info=player;
        if (wide) {
            LinearLayout split=put(player,box(true),FILL,0,1);
            artworkBox=put(split,new FrameLayout(this),0,FILL,1);
            put(split,new Space(this),16,1);
            info=put(split,box(false),0,FILL,1.24f);
        } else artworkBox=put(player,new FrameLayout(this),FILL,0,1);
        bigArt=art(27);
        bigArt.setElevation(dp(12));
        bigArt.setForeground(surface(0,0,dp(27),0x36ffffff));
        artworkBox.addView(bigArt,new FrameLayout.LayoutParams(1,1,Gravity.CENTER));
        ImageView cover=bigArt;
        artworkBox.addOnLayoutChangeListener((v,l,t,r,b,ol,ot,or,ob) -> {
            int size=Math.min(dp(480),Math.min(r-l,b-t)-dp(wide?12:24));
            if (size>0 && cover.getLayoutParams().width!=size)
                cover.setLayoutParams(new FrameLayout.LayoutParams(size,size,Gravity.CENTER));
        });
        lyricPanel=box(false);
        artworkBox.addView(lyricPanel);
        lyrics=put(lyricPanel,new LyricPane(this,wide),FILL,0,1);
        lyricTools=put(lyricPanel,box(true),FILL,48);
        earlier=put(lyricTools,button(s(R.string.earlier),() -> setDelay(lyricDelay-500)),0,44,1);
        offsetButton=put(lyricTools,button("",() -> setDelay(0)),0,44,1);
        offsetButton.setContentDescription(s(R.string.timing_reset));
        offsetButton.setTextColor(AMBER);
        later=put(lyricTools,button(s(R.string.later),() -> setDelay(lyricDelay+500)),0,44,1);
        reportButton=put(lyricTools,button(s(R.string.wrong_lyrics),this::confirmReport),0,44,1.55f);
        reportButton.setTextColor(ERR);
        for (TextView control:new TextView[]{earlier,offsetButton,later,reportButton}) {
            pad(control,2,0);
            paint(control,Color.TRANSPARENT,12);
            control.setAutoSizeTextTypeUniformWithConfiguration(10,14,1,android.util.TypedValue.COMPLEX_UNIT_SP);
        }
        lyricTools.setVisibility(GONE);
        bigArt.setFocusable(true);
        bigArt.setOnClickListener(v -> showLyrics(true));
        bigArt.setContentDescription(s(R.string.show_lyrics));
        if (!small) gap(info,6);
        // Only the credits scroll on short displays. The transport remains reachable.
        ScrollView metadata=wide ? put(info,new ScrollView(this),FILL,0,1)
                : put(info,new ScrollView(this),FILL,height<590?86:115);
        metadata.setFillViewport(true);
        LinearLayout labels=box(false);
        metadata.addView(labels);
        songTitle=put(labels,line("",wide && !small?28:23,TEXT,true),FILL,WRAP);
        songArtist=put(labels,line("",wide?17:15,DIM,false),FILL,WRAP);
        credits=put(labels,line("",wide?15:14,MINT,false),FILL,WRAP);
        labels.setFocusable(true);
        labels.setOnClickListener(v -> songInformation());
        details=put(labels,text("",13,AMBER,false),FILL,WRAP);
        details.setMaxLines(2);
        lead(details,R.drawable.speaker,AMBER,15);
        timeline=put(info,new SeekBar(this),FILL,small?36:48);
        timeline.setThumbTintList(ColorStateList.valueOf(MINT));
        timeline.setProgressTintList(ColorStateList.valueOf(MINT));
        timeline.setProgressBackgroundTintList(ColorStateList.valueOf(0xff2b424f));
        timeline.setContentDescription(s(R.string.position));
        timeline.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            @Override public void onStartTrackingTouch(SeekBar v) { dragging=true; }
            @Override public void onProgressChanged(SeekBar v,int value,boolean byUser) {
                if (byUser) elapsed.setText(time(value));
            }
            @Override public void onStopTrackingTouch(SeekBar v) { dragging=false; music.seek(v.getProgress()); }
        });
        LinearLayout stamps=put(info,box(true),FILL,18);
        elapsed=put(stamps,line("0:00",12,DIM,false),0,FILL,1);
        total=put(stamps,line("",12,DIM,false),WRAP,FILL);
        elapsed.setFontFeatureSettings("tnum");
        total.setFontFeatureSettings("tnum");
        elapsed.setTextColor(MINT);
        int toggleSize=small?58:wide?86:72;
        int stepSize=small?54:wide?72:56;
        LinearLayout controls=put(info,box(true),FILL,toggleSize+(small?4:14));
        controls.setGravity(Gravity.CENTER);
        put(controls,icon(R.drawable.prev,s(R.string.previous),() -> music.skip(-1)),0,stepSize,1);
        bigToggle=put(controls,icon(R.drawable.play,s(R.string.play),() -> music.toggle()),toggleSize,toggleSize);
        pad(bigToggle,15,15);
        accent(bigToggle,toggleSize/2);
        bigToggle.setElevation(dp(5));
        bigToggle.setColorFilter(INK);
        put(controls,icon(R.drawable.next,s(R.string.next),() -> music.skip(1)),0,stepSize,1);
        if (!small) gap(info,6);
        int modeSize=wide && !small?56:48;
        LinearLayout modes=put(info,box(true),FILL,modeSize);
        repeat=put(modes,button("",() -> {
            music.repeat=!music.repeat;
            updateRepeat();
        }),0,FILL,1);
        put(modes,new Space(this),12,1);
        lyricButton=put(modes,button("",() -> showLyrics(!lyricMode)),0,FILL,1);
        for(TextView option:new TextView[]{repeat,lyricButton})
            option.setAutoSizeTextTypeUniformWithConfiguration(11,wide?17:14,1,android.util.TypedValue.COMPLEX_UNIT_SP);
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
        repeat.setText(music.repeat?s(R.string.repeat_one):s(R.string.in_order));
        repeat.setTextColor(music.repeat?MINT:DIM);
        paint(repeat,music.repeat?0xff123a40:PANEL,16);
        lead(repeat,music.repeat?R.drawable.repeat_one:R.drawable.order,music.repeat?MINT:DIM,18);
        repeat.setSelected(music.repeat);
    }
    private void openQueue() {
        if (music==null || music.current==null) return;
        List<Item> tracks=music.tracks();
        String[] names=new String[tracks.size()];
        for (int i=0;i<names.length;i++) {
            Item track=tracks.get(i);
            names[i]=(i+1)+"   "+Words.title(track)+"  ·  "+Words.artist(track);
        }
        new AlertDialog.Builder(this).setTitle(s(R.string.queue_title,count(R.plurals.track_count,names.length)))
                .setSingleChoiceItems(names,music.index(),(dialog,position) -> {
                    dialog.dismiss();
                    if (music!=null && music.current!=null) {
                        lyricMode=automaticLyrics();
                        music.go(position);
                    }
                }).setNegativeButton(s(R.string.close),null).show();
    }
    private void tintPlayer(Bitmap cover) {
        tintedCover=cover;
        int tint=0xff164350;
        if (cover!=null && cover.getConfig()!=Bitmap.Config.HARDWARE) {
            int r=0,g=0,b=0;
            for(int y=0;y<6;y++) for (int x=0;x<6;x++) {
                int px=cover.getPixel(cover.getWidth()*(2*x+1)/12,cover.getHeight()*(2*y+1)/12);
                r+=Color.red(px); g+=Color.green(px); b+=Color.blue(px);
            }
            tint=Color.rgb(12+r/155,34+g/155,50+b/155);
        }
        player.setBackground(new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,new int[]{tint,0xff0c2130,BG}));
    }
    private void expand(boolean show) {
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
            showLyrics(lyricMode);
            progress();
        }
    }
    private void showLyrics(boolean show) {
        boolean changed=lyricMode!=show;
        lyricMode=show;
        bigArt.setVisibility(show?GONE:VISIBLE);
        lyricPanel.setVisibility(show?VISIBLE:GONE);
        lyricButton.setText(show?s(R.string.cover):s(R.string.lyrics));
        lyricButton.setTextColor(show?MINT:DIM);
        paint(lyricButton,show?0xff123a40:PANEL,16);
        lead(lyricButton,show?R.drawable.albums:R.drawable.lyrics,show?MINT:DIM,18);
        lyricButton.setSelected(show);
        if (!show || music.current==null) return;
        Item song=music.current;
        if (lyricFor==song && !(changed && lyricFailed)) {
            if (lyrics.getTag()!=song) displayLyrics();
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
                    reportButton.setEnabled(false);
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
        lyrics.display(lyricText,lyricFailed,hidden);
        boolean synced=lyricText!=null && lyricText.synced();
        boolean feedback=api.nativeAccess() && lyricText!=null && !lyricText.text.isEmpty();
        lyricTools.setVisibility(synced || feedback?VISIBLE:GONE);
        for (TextView control:new TextView[]{earlier,offsetButton,later}) control.setVisibility(synced?VISIBLE:GONE);
        reportButton.setVisibility(feedback?VISIBLE:GONE);
        reportButton.setEnabled(lyricFor!=null && !reporting.contains(lyricFor.id));
        if (synced) setDelay(lyricDelay); else progress();
    }
    private void refresh() {
        if (api==null || music==null || home==null) return;
        Item song=music.current;
        if (lyricFor!=null && lyricFor!=song) {
            lyricId++;
            lyricFor=null;
            lyricDelay=0;
            lyricText=null;
            lyricTools.setVisibility(GONE);
            lyricFailed=false;
            lyrics.setTag(null);
            lyrics.display(null,false);
        }
        rows.notifyDataSetChanged();
        mini.setVisibility(song==null?GONE:VISIBLE);
        Library.Bookmark mark=api.bookmark;
        resumeCard.setVisibility(song==null && mark!=null?VISIBLE:GONE);
        if (mark!=null && song==null) {
            resumeCard.setEnabled(!resuming);
            String label=mark.title.isEmpty()?s(R.string.untitled):mark.title;
            resumeCard.setText(resuming?s(R.string.loading):s(R.string.resume_song,label)+
                    (mark.position>0?"    "+time(mark.position):""));
        }
        if (song==null) { expand(false); return; }
        favoriteButton(playerHeart,song);
        queue.setText(s(R.string.queue_status,music.number()));
        miniTitle.setText(Words.title(song));
        songTitle.setText(Words.title(song));
        songArtist.setText(Words.artist(song)+(song.album.isEmpty()?"":"  ·  "+song.album));
        String extra=song.composer.isEmpty()?"":s(R.string.composer,song.composer);
        if (!song.albumArtist.isEmpty() && !song.albumArtist.equals(song.artist))
            extra+=(extra.isEmpty()?"":"    ")+s(R.string.album_artist,song.albumArtist);
        credits.setText(extra);
        credits.setVisibility(extra.isEmpty()?GONE:VISIBLE);
        String error=music.error();
        String status=error.isEmpty() ? (music.buffering?s(music.recovering()?R.string.recovering:R.string.buffering):Words.artist(song)) : error;
        miniArtist.setText(status);
        details.setTextColor(error.isEmpty()?AMBER:ERR);
        details.setText(!error.isEmpty() || music.buffering ? status : music.converted ?
                s(R.string.converted) : (song.format.isEmpty()?"":song.format+"  ·  ")+s(R.string.original));
        Bitmap art=music.artwork!=null ? music.artwork : cache.get(song.art);
        if (art!=tintedCover) tintPlayer(art);
        for (ImageView image : new ImageView[]{bigArt,miniArt}) {
            if (art==null) image.setImageDrawable(placeholder(song));
            else image.setImageBitmap(art);
        }
        for (ImageButton button : new ImageButton[]{miniToggle,bigToggle}) {
            button.setImageResource(music.requested()?R.drawable.pause:R.drawable.play);
            button.setContentDescription(music.requested()?s(R.string.pause):s(R.string.play));
        }
        updateRepeat();
        if (opened) showLyrics(lyricMode);
        progress();
    }
    private static String time(int ms) {
        int seconds=Math.max(0,ms/1000);
        return String.format(Locale.ROOT,"%d:%02d",seconds/60,seconds%60);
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
        elapsed.setText(time(current));
        total.setText(time(duration));
        if (lyricMode) lyrics.update(current-lyricDelay);
    }
    private final Runnable clock=new Runnable() {
        @Override public void run() {
            if (active) { progress(); ui.postDelayed(this,opened && lyricMode && lyricText!=null && lyricText.synced()?240:600); }
        }
    };
}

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
    private int pageId;
    private volatile int lyricId;
    private boolean loading, hasMore;
    private Exception pageFailure;
    private Lyrics lyricText;
    private boolean lyricFailed;
    private Item lyricFor;
    private String query="", albumTitle="";
    private Section section=Section.TRACKS;
    private FrameLayout root, artworkBox;
    private LinearLayout home, player, mini, tabs;
    private TextView hint, footer, miniTitle, miniArtist, songTitle, songArtist, details, elapsed, total, queue,
            credits, lyricButton, repeat, albumBar;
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
            section = Section.valueOf(saved.getString("section","TRACKS"));
            query = saved.getString("query","");
            albumTitle = saved.getString("album","");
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
        out.putString("album",albumTitle);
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
        else if (api!=null && section==Section.ALBUM) select(Section.ALBUMS,"");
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
                    api = null;
                    music.end();
                    music.setLibrary(null);
                    music.repeat = false;
                    Vault.clear(this);
                    cache.evictAll();
                    section = Section.TRACKS;
                    query = albumTitle = "";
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
        try { startActivity(new Intent(Intent.ACTION_VIEW,Uri.parse(api.base+"/app/#/studio"))); }
        catch (ActivityNotFoundException e) { toast(s(R.string.no_browser)); }
    }
    private void menu(View anchor) {
        PopupMenu popup = new PopupMenu(this,anchor);
        popup.getMenu().add(0,1,0,s(R.string.reload));
        if (music.current!=null) popup.getMenu().add(0,2,1,s(R.string.stop_player));
        popup.getMenu().add(0,4,2,s(R.string.language_picker));
        popup.getMenu().add(0,5,3,s(R.string.car_allow)).setCheckable(true).setChecked(CarBrowserService.enabled(this));
        popup.getMenu().add(0,3,4,s(R.string.change_server));
        popup.setOnMenuItemClickListener(row -> {
            switch(row.getItemId()) {
                case 1: select(section,query); break;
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
        home.setPadding(dp(16),dp(compact?0:6),dp(16),dp(8));
        root.addView(home);
        LinearLayout header = put(home,box(true),FILL,compact?48:60);
        ImageView mark = put(header,new ImageView(this),45,45);
        mark.setImageResource(R.drawable.logo);
        boolean wideHeader=getResources().getConfiguration().screenWidthDp>=410;
        TextView brand=put(header,line(wideHeader?s(R.string.app_name):"Sunrain",19,TEXT,true),0,FILL,1);
        brand.setAutoSizeTextTypeUniformWithConfiguration(13,19,1,android.util.TypedValue.COMPLEX_UNIT_SP);
        brand.setPadding(dp(4),0,0,0);
        put(header,languageButton(true,this::switchLibraryLanguage),46,46);
        TextView manage=put(header,button(s(R.string.studio),this::studio),Words.english()?79:67,46);
        manage.setAutoSizeTextTypeUniformWithConfiguration(11,14,1,android.util.TypedValue.COMPLEX_UNIT_SP);
        pad(manage,4,0);
        manage.setContentDescription(s(R.string.open_studio));
        manage.setCompoundDrawablesRelative(null,null,glyph(R.drawable.external,MINT,16),null);
        manage.setCompoundDrawablePadding(dp(3));
        paint(manage,Color.TRANSPARENT,14);
        manage.setVisibility(GONE);
        requests.execute(() -> {
            try {
                if (server.currentAdmin()) post(() -> {
                    if (api==server) manage.setVisibility(VISIBLE);
                });
            } catch (Exception ignored) { /* Hide the entry on an unverified session. */ }
        });
        ImageButton settings = put(header,icon(R.drawable.more,s(R.string.more_options),() -> {}),48,48);
        settings.setOnClickListener(this::menu);
        gap(home,compact?0:8);
        LinearLayout bar = put(home,box(true),FILL,48);
        bar.setBackground(surface(0xff122c3b,PANEL,dp(16),0xff294151));
        search = put(bar,entry(s(R.string.search_hint),InputType.TYPE_CLASS_TEXT),0,FILL,1);
        search.setBackground(null);
        search.setPadding(dp(14),0,0,0);
        lead(search,R.drawable.search,DIM,20);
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
            }
        });
        TextView searchButton=put(bar,button(s(R.string.search),this::search),Words.english()?75:61,FILL);
        paint(searchButton,Color.TRANSPARENT,15);
        gap(home,compact?5:14);
        tabs = put(home,box(true),FILL,46);
        String[] titles = {s(R.string.songs),s(R.string.albums),s(R.string.favorites),s(R.string.shuffle)};
        for (int i=0;i<titles.length;i++) {
            Section tab=Section.values()[i];
            TextView switcher=put(tabs,button(titles[i],() -> select(tab,"")),0,FILL,1);
            pad(switcher,4,0);
            switcher.setAutoSizeTextTypeUniformWithConfiguration(11,14,1,android.util.TypedValue.COMPLEX_UNIT_SP);
        }
        albumBar = put(home,button("",() -> select(Section.ALBUMS,"")),FILL,46);
        albumBar.setGravity(Gravity.CENTER_VERTICAL);
        lead(albumBar,R.drawable.back,MINT,22);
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
        makeMini();
        makePlayer();
        if (keepPage) {
            displaySection(section,query);
            renderPage();
        } else select(section,query);
        refresh();
        expand(opened && music.current!=null);
    }
    private void search() { select(Section.TRACKS,search.getText().toString().trim()); }
    private void select(Section tab,String value) {
        section = tab;
        query = value;
        displaySection(tab,value);
        items.clear();
        load(false);
    }
    private void displaySection(Section tab,String value) {
        keyboardOff();
        search.clearFocus();
        search.setText(tab == Section.TRACKS ? value : "");
        for(int i=0;i<tabs.getChildCount();i++) {
            TextView t = (TextView)tabs.getChildAt(i);
            boolean checked = i == tab.ordinal();
            if (checked) accent(t,15); else paint(t,Color.TRANSPARENT,15);
            t.setTextColor(checked?INK:DIM);
            if (getResources().getConfiguration().screenWidthDp>=(Words.english()?435:340) && getResources().getConfiguration().fontScale<=1.15f) {
                int[] icons={R.drawable.tracks,R.drawable.albums,R.drawable.heart,R.drawable.shuffle};
                lead(t,icons[i],checked?INK:DIM,17);
                t.setCompoundDrawablePadding(dp(5));
            }
            t.setSelected(checked);
        }
        albumBar.setText(albumTitle.isEmpty()?s(R.string.untitled):albumTitle);
        albumBar.setVisibility(tab==Section.ALBUM?VISIBLE:GONE);
        tabs.setVisibility(tab==Section.ALBUM?GONE:VISIBLE);
    }
    private void renderPage() {
        boolean empty=items.isEmpty();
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
    private void load(boolean more) {
        int ticket=++pageId, start=items.size();
        Library server = api;
        Section tab = section;
        String term = query;
        loading=true;
        pageFailure=null;
        renderPage();
        requests.execute(() -> {
            try {
                List<Item> batch = server.browse(tab,term,start);
                post(() -> {
                    if (ticket!=pageId || api!=server) return;
                    items.addAll(batch);
                    loading=false;
                    hasMore=(tab==Section.TRACKS || tab==Section.ALBUMS) && batch.size()==Library.PAGE;
                    renderPage();
                    if (!more) list.setSelection(0);
                });
            } catch(Exception e) {
                post(() -> {
                    if (ticket!=pageId || api!=server) return;
                    loading=false;
                    pageFailure=e;
                    renderPage();
                });
            }
        });
    }

    private final class Row extends LinearLayout {
        final ImageView picture;
        final TextView title, artist, time;
        volatile String thumbKey;
        Row() {
            super(MainActivity.this);
            setOrientation(HORIZONTAL);
            setGravity(Gravity.CENTER_VERTICAL);
            setLayoutParams(new AbsListView.LayoutParams(FILL,dp(76)));
            pad(this,7,0);
            picture = put(this,art(12),53,53);
            LinearLayout labels = put(this,box(false),0,FILL,1);
            pad(labels,12,0);
            title = put(labels,line("",16,TEXT,true),FILL,WRAP);
            gap(labels,3);
            artist = put(labels,line("",13,DIM,false),FILL,WRAP);
            time = put(this,line("",12,DIM,false),WRAP,FILL);
        }
        void show(Item song,int index) {
            boolean current = !song.collection && music.current!=null && music.current.id.equals(song.id);
            paint(this,current?0xff12343d:Color.TRANSPARENT,17);
            title.setTextColor(current?MINT:TEXT);
            title.setCompoundDrawablesRelative(null,null,null,null);
            if (current) lead(title,R.drawable.tracks,AMBER,16);
            title.setText(Words.title(song));
            artist.setText(Words.artist(song)+(song.album.isEmpty() ? "" : "  ·  "+song.album));
            time.setText(song.collection?count(R.plurals.track_count,song.count)+"  ›":time(song.duration*1000));
            time.setTextColor(current?AMBER:DIM);
            time.setFontFeatureSettings("tnum");
            thumbnail(this,song);
            setOnClickListener(v -> {
                if (song.collection) {
                    albumTitle = song.title;
                    select(Section.ALBUM,song.id);
                } else if (music!=null) {
                    keyboardOff();
                    startService(new Intent(MainActivity.this,PlaybackService.class));
                    music.play(items,index);
                    expand(true);
                }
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
        lyrics=new LyricPane(this,wide);
        artworkBox.addView(lyrics);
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
                    if (music!=null && music.current!=null) music.go(position);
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
        lyrics.setVisibility(show?VISIBLE:GONE);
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
    private void displayLyrics() {
        lyrics.setTag(lyricFor);
        lyrics.display(lyricText,lyricFailed);
        progress();
    }
    private void refresh() {
        if (api==null || music==null || home==null) return;
        Item song=music.current;
        if (lyricFor!=null && lyricFor!=song) {
            lyricId++;
            lyricFor=null;
            lyricText=null;
            lyricFailed=false;
            lyrics.setTag(null);
            lyrics.display(null,false);
        }
        rows.notifyDataSetChanged();
        mini.setVisibility(song==null?GONE:VISIBLE);
        if (song==null) { expand(false); return; }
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
        if (lyricMode) lyrics.update(current);
    }
    private final Runnable clock=new Runnable() {
        @Override public void run() {
            if (active) { progress(); ui.postDelayed(this,opened && lyricMode && lyricText!=null && lyricText.synced()?240:600); }
        }
    };
}

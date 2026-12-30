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
    private int pageId, lyricId;
    private String query="", albumTitle="", lyricFor="";
    private Section section=Section.TRACKS;
    private FrameLayout root, artworkBox;
    private LinearLayout home, player, mini, tabs;
    private TextView hint, footer, miniTitle, miniArtist, songTitle, songArtist, details, elapsed, total, queue,
            words, lyricButton, repeat, albumBar;
    private ScrollView lyrics;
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
                    if (saved == null) login(); else library(saved);
                });
            });
        }
        @Override public void onServiceDisconnected(ComponentName name) {
            music = null;
            api = null;
            waiting("正在重新连接播放器…");
        }
    };
    private void post(Runnable action) {
        ui.post(() -> { if (!isDestroyed() && !isFinishing()) action.run(); });
    }
    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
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
        waiting("正在打开曲库…");
        bound = bindService(new Intent(this,PlaybackService.class),binding,BIND_AUTO_CREATE);
        if (!bound) waiting("播放器启动失败，请重新打开应用");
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
        if (e instanceof Library.Error) return e.getMessage();
        if (e instanceof org.json.JSONException) return "响应格式异常，请确认服务器地址和版本";
        return "无法连接音乐服务器，请检查网络与地址";
    }
    private void login() {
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
        center(put(column,text("Sunrain 音乐",30,TEXT,true),FILL,WRAP));
        gap(column,4);
        center(put(column,text("登录你的私人曲库",15,DIM,false),FILL,WRAP));
        gap(column,22);
        put(column,text("音乐服务器",13,MINT,true),FILL,27);
        EditText host = put(column,entry("https://你的服务器地址",InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_URI),FILL,54);
        host.setContentDescription("音乐服务器根地址");
        host.setImportantForAutofill(IMPORTANT_FOR_AUTOFILL_NO);
        host.setSaveEnabled(false);
        lead(host,R.drawable.server,DIM,19);
        host.setText(BuildOptions.DEFAULT_SERVER);
        gap(column,12);
        put(column,text("曲库账号",13,MINT,true),FILL,27);
        EditText name = put(column,entry("用户名",InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS),FILL,54);
        name.setAutofillHints(AUTOFILL_HINT_USERNAME);
        lead(name,R.drawable.person,DIM,19);
        gap(column,12);
        FrameLayout passwordRow=put(column,new FrameLayout(this),FILL,54);
        EditText password = entry("密码",InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD);
        passwordRow.addView(password);
        password.setPadding(dp(15),0,dp(54),0);
        lead(password,R.drawable.lock,DIM,19);
        password.setAutofillHints(AUTOFILL_HINT_PASSWORD);
        password.setSaveEnabled(false);
        password.setImeOptions(EditorInfo.IME_ACTION_DONE|EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING);
        ImageButton reveal = icon(R.drawable.eye,"显示密码",() -> {});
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
            reveal.setContentDescription(show?"隐藏密码":"显示密码");
        });
        CheckBox remember=put(column,new CheckBox(this),FILL,48);
        remember.setChecked(true);
        remember.setText(" 在此设备上保持登录");
        remember.setTextSize(14);
        remember.setTextColor(DIM);
        TextView message = put(column,text("",13,ERR,false),FILL,WRAP);
        message.setVisibility(GONE);
        message.setAccessibilityLiveRegion(ACCESSIBILITY_LIVE_REGION_POLITE);
        message.setPadding(0,0,0,dp(10));
        TextView submit = put(column,line("登录曲库",16,INK,true),FILL,54);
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
            for (View field:new View[]{host,name,password,reveal,remember,submit}) field.setEnabled(false);
            submit.setText("正在连接…");
            requests.execute(() -> {
                try {
                    Library loggedIn = Library.login(base,user,secret);
                    post(() -> {
                        if (music == null) return;
                        password.setText("");
                        if (remember.isChecked()) {
                            try { Vault.save(this,loggedIn); }
                            catch (Exception e) { Vault.clear(this); toast("本机无法加密保存，本次登录仅临时有效"); }
                        } else Vault.clear(this);
                        library(loggedIn);
                    });
                } catch (Exception ex) {
                    post(() -> {
                        message.setText(problem(ex));
                        message.setVisibility(VISIBLE);
                        submit.setText("登录曲库");
                        for (View field:new View[]{host,name,password,reveal,remember,submit}) field.setEnabled(true);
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
        note.setText(http?"HTTP 会明文传输密码，请仅在可信内网使用。":"远程连接请使用 HTTPS。保持登录时，播放凭据会加密保存在本机。");
    }
    private abstract static class OnTextChange implements TextWatcher {
        @Override public void beforeTextChanged(CharSequence s,int start,int count,int after) {}
        @Override public void onTextChanged(CharSequence s,int start,int before,int count) {}
    }
    private void logout() {
        new AlertDialog.Builder(this).setTitle("退出当前账号？").setMessage("将停止播放并清除本机登录凭据。")
                .setNegativeButton("取消",null).setPositiveButton("退出登录",(d,i) -> {
                    pageId++; lyricId++;
                    api = null;
                    music.end();
                    music.library = null;
                    music.repeat = false;
                    Vault.clear(this);
                    cache.evictAll();
                    section = Section.TRACKS;
                    query = albumTitle = lyricFor = "";
                    items.clear();
                    home = player = null;
                    tintedCover = null;
                    login();
                }).show();
    }
    private void studio() {
        try { startActivity(new Intent(Intent.ACTION_VIEW,Uri.parse(api.base+"/app/#/studio"))); }
        catch (ActivityNotFoundException e) { toast("请安装浏览器后再打开管理页"); }
    }
    private void menu(View anchor) {
        PopupMenu popup = new PopupMenu(this,anchor);
        popup.getMenu().add(0,1,0,"刷新曲库");
        if (music.current!=null) popup.getMenu().add(0,2,1,"停止播放");
        popup.getMenu().add(0,3,2,"退出或更换服务器");
        popup.setOnMenuItemClickListener(row -> {
            switch(row.getItemId()) {
                case 1: select(section,query); break;
                case 2: music.end(); break;
                case 3: logout(); break;
            }
            return true;
        });
        popup.show();
    }
    private void library(Library server) {
        api = server;
        music.library = api;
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
        TextView brand=put(header,line("Sunrain 音乐",19,TEXT,true),0,FILL,1);
        brand.setPadding(dp(4),0,0,0);
        TextView manage=put(header,button("整理",this::studio),74,46);
        manage.setContentDescription("在浏览器打开刮削整理");
        manage.setCompoundDrawablesRelative(null,null,glyph(R.drawable.external,MINT,16),null);
        manage.setCompoundDrawablePadding(dp(3));
        paint(manage,Color.TRANSPARENT,14);
        ImageButton settings = put(header,icon(R.drawable.more,"更多选项",() -> {}),48,48);
        settings.setOnClickListener(this::menu);
        gap(home,compact?0:8);
        LinearLayout bar = put(home,box(true),FILL,48);
        bar.setBackground(surface(0xff122c3b,PANEL,dp(16),0xff294151));
        search = put(bar,entry("歌曲、歌手或专辑",InputType.TYPE_CLASS_TEXT),0,FILL,1);
        search.setBackground(null);
        search.setPadding(dp(14),0,0,0);
        lead(search,R.drawable.search,DIM,20);
        search.setImeOptions(EditorInfo.IME_ACTION_SEARCH);
        search.setOnEditorActionListener((v,id,event) -> { search(); return true; });
        clearSearch=put(bar,icon(R.drawable.clear,"清空搜索",() -> {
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
        TextView searchButton=put(bar,button("搜索",this::search),61,FILL);
        paint(searchButton,Color.TRANSPARENT,15);
        gap(home,compact?5:14);
        tabs = put(home,box(true),FILL,46);
        String[] titles = {"歌曲","专辑","收藏","随机"};
        for (int i=0;i<titles.length;i++) {
            Section tab=Section.values()[i];
            TextView switcher=put(tabs,button(titles[i],() -> select(tab,"")),0,FILL,1);
            pad(switcher,4,0);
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
        footer = button("加载更多",() -> load(true));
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
        select(section,query);
        refresh();
        expand(opened && music.current!=null);
    }
    private void search() { select(Section.TRACKS,search.getText().toString().trim()); }
    private void select(Section tab,String value) {
        section = tab;
        query = value;
        keyboardOff();
        search.clearFocus();
        search.setText(tab == Section.TRACKS ? value : "");
        for(int i=0;i<tabs.getChildCount();i++) {
            TextView t = (TextView)tabs.getChildAt(i);
            boolean checked = i == tab.ordinal();
            if (checked) accent(t,15); else paint(t,Color.TRANSPARENT,15);
            t.setTextColor(checked?INK:DIM);
            if (getResources().getConfiguration().screenWidthDp>=340 && getResources().getConfiguration().fontScale<=1.15f) {
                int[] icons={R.drawable.tracks,R.drawable.albums,R.drawable.heart,R.drawable.shuffle};
                lead(t,icons[i],checked?INK:DIM,17);
                t.setCompoundDrawablePadding(dp(5));
            }
            t.setSelected(checked);
        }
        albumBar.setText(albumTitle);
        albumBar.setVisibility(tab==Section.ALBUM?VISIBLE:GONE);
        tabs.setVisibility(tab==Section.ALBUM?GONE:VISIBLE);
        items.clear();
        rows.notifyDataSetChanged();
        list.setVisibility(GONE);
        hint.setVisibility(VISIBLE);
        hint.setText("正在读取曲库…");
        hint.setEnabled(false);
        load(false);
    }
    private void load(boolean more) {
        int ticket=++pageId, start=items.size();
        Library server = api;
        Section tab = section;
        String term = query;
        footer.setEnabled(false);
        footer.setText("加载中…");
        requests.execute(() -> {
            try {
                List<Item> batch = server.browse(tab,term,start);
                post(() -> {
                    if (ticket!=pageId || api!=server) return;
                    items.addAll(batch);
                    boolean next = (tab==Section.TRACKS || tab==Section.ALBUMS) && batch.size()==Library.PAGE;
                    footer.setEnabled(next);
                    footer.setText(next?"加载更多":"共 "+items.size()+" 项");
                    footer.setTextColor(next?MINT:DIM);
                    if (items.isEmpty()) {
                        hint.setEnabled(true);
                        hint.setText(tab==Section.FAVORITES?"还没有收藏歌曲\n轻触刷新":
                                term.isEmpty()?"曲库中暂无可播放内容\n轻触刷新":"没有找到歌曲，请换个关键词");
                    } else {
                        hint.setVisibility(GONE);
                        list.setVisibility(VISIBLE);
                        rows.notifyDataSetChanged();
                        if (!more) list.setSelection(0);
                    }
                });
            } catch(Exception e) {
                post(() -> {
                    if (ticket!=pageId || api!=server) return;
                    if (more) { footer.setEnabled(true); footer.setText("加载失败，点此重试"); }
                    else { hint.setEnabled(true); hint.setText(problem(e)+"\n轻触重试"); }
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
            title.setText(song.title);
            artist.setText(song.artist+(song.album.isEmpty() ? "" : "  ·  "+song.album));
            time.setText(song.collection?song.count+" 首  ›":time(song.duration*1000));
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
        mini.setOnClickListener(v -> expand(true));
        miniArt=put(row,art(13),52,52);
        LinearLayout labels=put(row,box(false),0,FILL,1);
        pad(labels,10,0);
        miniTitle=put(labels,line("",15,TEXT,true),FILL,WRAP);
        gap(labels,2);
        miniArtist=put(labels,line("",13,DIM,false),FILL,WRAP);
        miniToggle=put(row,icon(R.drawable.play,"播放",() -> music.toggle()),46,46);
        miniToggle.setColorFilter(INK);
        accent(miniToggle,24);
        put(row,icon(R.drawable.next,"下一首",() -> music.skip(1)),48,48);
        miniProgress=put(mini,new ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal),FILL,3);
        miniProgress.setProgressTintList(ColorStateList.valueOf(MINT));
        miniProgress.setProgressBackgroundTintList(ColorStateList.valueOf(0x30000000));
    }
    private void makePlayer() {
        player=box(false);
        tintPlayer(null);
        player.setPadding(dp(20),dp(6),dp(20),dp(12));
        root.addView(player);
        LinearLayout top=put(player,box(true),FILL,48);
        put(top,icon(R.drawable.down,"收起播放器",() -> expand(false)),48,48);
        LinearLayout title=put(top,box(true),0,FILL,1);
        title.setGravity(Gravity.CENTER);
        queue=put(title,button("",this::openQueue),WRAP,46);
        queue.setTextColor(TEXT);
        lead(queue,R.drawable.queue,MINT,19);
        paint(queue,Color.TRANSPARENT,18);
        put(top,icon(R.drawable.stop,"停止播放",() -> music.end()),48,48);
        boolean wide=getResources().getConfiguration().orientation==
                android.content.res.Configuration.ORIENTATION_LANDSCAPE;
        LinearLayout info=player;
        if (wide) {
            LinearLayout split=put(player,box(true),FILL,0,1);
            artworkBox=put(split,new FrameLayout(this),0,FILL,1);
            put(split,new Space(this),14,1);
            ScrollView right=put(split,new ScrollView(this),0,FILL,1.2f);
            right.setFillViewport(true);
            info=box(false);
            right.addView(info);
        } else artworkBox=put(player,new FrameLayout(this),FILL,0,1);
        bigArt=art(27);
        bigArt.setElevation(dp(12));
        bigArt.setForeground(surface(0,0,dp(27),0x36ffffff));
        artworkBox.addView(bigArt,new FrameLayout.LayoutParams(1,1,Gravity.CENTER));
        artworkBox.addOnLayoutChangeListener((v,l,t,r,b,ol,ot,or,ob) -> {
            int size=Math.min(dp(440),Math.min(r-l,b-t)-dp(30));
            if (size>0 && bigArt.getLayoutParams().width!=size)
                bigArt.setLayoutParams(new FrameLayout.LayoutParams(size,size,Gravity.CENTER));
        });
        lyrics=new ScrollView(this);
        artworkBox.addView(lyrics);
        lyrics.setBackground(surface(0x48143444,0x1a214858,dp(24),0x1859baa8));
        lyrics.setVerticalScrollBarEnabled(false);
        words=text("",18,TEXT,false);
        words.setGravity(Gravity.CENTER_HORIZONTAL);
        words.setLineSpacing(dp(9),1.15f);
        pad(words,12,26);
        lyrics.addView(words);
        bigArt.setOnClickListener(v -> showLyrics(true));
        bigArt.setContentDescription("查看歌词");
        gap(info,8);
        songTitle=put(info,line("",24,TEXT,true),FILL,WRAP);
        gap(info,3);
        songArtist=put(info,line("",15,DIM,false),FILL,WRAP);
        details=put(info,line("",12,AMBER,false),FILL,26);
        lead(details,R.drawable.speaker,AMBER,15);
        timeline=put(info,new SeekBar(this),FILL,40);
        timeline.setThumbTintList(ColorStateList.valueOf(MINT));
        timeline.setProgressTintList(ColorStateList.valueOf(MINT));
        timeline.setProgressBackgroundTintList(ColorStateList.valueOf(0xff2b424f));
        timeline.setContentDescription("播放进度");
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
        LinearLayout controls=put(info,box(true),FILL,86);
        controls.setGravity(Gravity.CENTER);
        ImageButton prev=put(controls,icon(R.drawable.prev,"上一首",() -> music.skip(-1)),0,56,1);
        prev.setScaleType(ImageView.ScaleType.FIT_CENTER);
        bigToggle=put(controls,icon(R.drawable.play,"播放",() -> music.toggle()),72,72);
        pad(bigToggle,15,15);
        accent(bigToggle,36);
        bigToggle.setElevation(dp(5));
        bigToggle.setColorFilter(INK);
        put(controls,icon(R.drawable.next,"下一首",() -> music.skip(1)),0,56,1);
        gap(info,6);
        LinearLayout modes=put(info,box(true),FILL,48);
        repeat=put(modes,button("",() -> {
            music.repeat=!music.repeat;
            updateRepeat();
        }),0,48,1);
        put(modes,new Space(this),12,1);
        lyricButton=put(modes,button("",() -> showLyrics(!lyricMode)),0,48,1);
    }
    private void updateRepeat() {
        repeat.setText(music.repeat?"单曲循环":"顺序播放");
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
            names[i]=(i+1)+"   "+track.title+"  ·  "+track.artist;
        }
        new AlertDialog.Builder(this).setTitle("播放队列  ·  "+names.length+" 首")
                .setSingleChoiceItems(names,music.index(),(dialog,position) -> {
                    dialog.dismiss();
                    if (music!=null && music.current!=null) music.go(position);
                }).setNegativeButton("关闭",null).show();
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
        player.setVisibility(show?VISIBLE:GONE);
        home.setVisibility(show?GONE:VISIBLE);
        if (show) {
            keyboardOff();
            showLyrics(lyricMode);
            progress();
        }
    }
    private void showLyrics(boolean show) {
        lyricMode=show;
        bigArt.setVisibility(show?GONE:VISIBLE);
        lyrics.setVisibility(show?VISIBLE:GONE);
        lyricButton.setText(show?"封面":"歌词");
        lyricButton.setTextColor(show?MINT:DIM);
        paint(lyricButton,show?0xff123a40:PANEL,16);
        lead(lyricButton,show?R.drawable.albums:R.drawable.lyrics,show?MINT:DIM,18);
        lyricButton.setSelected(show);
        if (!show || music.current==null) return;
        Item song=music.current;
        if (lyricFor.equals(song.id)) return;
        lyricFor=song.id;
        words.setText("正在读取歌词…");
        lyrics.scrollTo(0,0);
        int request=++lyricId;
        Library server=api;
        requests.execute(() -> {
            try {
                String body=server.lyrics(song);
                post(() -> {
                    if (request==lyricId && api==server) words.setText(body.isEmpty()?"这首歌暂无歌词":body);
                });
            } catch(Exception e) {
                post(() -> {
                    if (request==lyricId && api==server) {
                        lyricFor="";
                        words.setText("未能读取歌词，切换到封面再试");
                    }
                });
            }
        });
    }
    private void refresh() {
        if (api==null || music==null || home==null) return;
        Item song=music.current;
        rows.notifyDataSetChanged();
        mini.setVisibility(song==null?GONE:VISIBLE);
        if (song==null) { expand(false); return; }
        queue.setText("播放队列   "+music.number());
        miniTitle.setText(song.title);
        songTitle.setText(song.title);
        songArtist.setText(song.artist+(song.album.isEmpty()?"":"  ·  "+song.album));
        String status=music.error.isEmpty() ? (music.buffering?"正在缓冲…":song.artist) : music.error;
        miniArtist.setText(status);
        details.setTextColor(music.error.isEmpty()?AMBER:ERR);
        details.setText(!music.error.isEmpty() || music.buffering ? status : music.converted ?
                "MP3  ·  兼容播放，暂不支持拖动" : (song.format.isEmpty()?"":song.format+"  ·  ")+"原音频");
        Bitmap art=music.artwork!=null ? music.artwork : cache.get(song.art);
        if (art!=tintedCover) tintPlayer(art);
        for (ImageView image : new ImageView[]{bigArt,miniArt}) {
            if (art==null) image.setImageDrawable(placeholder(song));
            else image.setImageBitmap(art);
        }
        for (ImageButton button : new ImageButton[]{miniToggle,bigToggle}) {
            button.setImageResource(music.requested()?R.drawable.pause:R.drawable.play);
            button.setContentDescription(music.requested()?"暂停":"播放");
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
    }
    private final Runnable clock=new Runnable() {
        @Override public void run() {
            if (active) { progress(); ui.postDelayed(this,600); }
        }
    };
}

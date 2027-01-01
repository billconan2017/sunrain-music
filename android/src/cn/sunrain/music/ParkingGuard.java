// SPDX-License-Identifier: GPL-3.0-only
package cn.sunrain.music;

import android.content.Context;
import android.content.pm.PackageManager;
import java.lang.reflect.Proxy;

/** android.car is an optional platform library, absent from the phone SDK.
 * AAOS must explicitly permit unrestricted UIs. Missing or lost service denies video. */
final class ParkingGuard implements AutoCloseable {
    private Object car,manager,listener;
    private boolean automotive;
    boolean allow(Context context,Runnable onRestricted) {
        automotive=context.getPackageManager().hasSystemFeature(PackageManager.FEATURE_AUTOMOTIVE);
        if (!automotive) return true;
        try {
            Class<?> type=Class.forName("android.car.Car");
            car=type.getMethod("createCar",Context.class).invoke(null,context);
            manager=type.getMethod("getCarManager",String.class).invoke(car,"uxrestriction");
            Class<?> api=Class.forName("android.car.drivingstate.CarUxRestrictionsManager$OnUxRestrictionsChangedListener");
            listener=Proxy.newProxyInstance(api.getClassLoader(),new Class<?>[]{api},(proxy,method,args) -> {
                switch (method.getName()) {
                    case "hashCode": return System.identityHashCode(proxy);
                    case "equals": return args[0]==proxy;
                    case "toString": return "Xibao Music";
                    case "onUxRestrictionsChanged":
                        if (!permitted(args[0])) onRestricted.run();
                        break;
                }
                return null;
            });
            manager.getClass().getMethod("registerListener",api).invoke(manager,listener);
            return permitted();
        } catch (Exception | LinkageError failure) { return false; }
    }
    private boolean permitted(Object state) {
        try {
            return Boolean.FALSE.equals(state.getClass().getMethod("isRequiresDistractionOptimization").invoke(state));
        } catch (Exception | LinkageError failure) { return false; }
    }
    boolean permitted() {
        if (!automotive) return true;
        try {
            if (!Boolean.TRUE.equals(car.getClass().getMethod("isConnected").invoke(car))) return false;
            return permitted(manager.getClass().getMethod("getCurrentCarUxRestrictions").invoke(manager));
        } catch (Exception | LinkageError failure) { return false; }
    }
    @Override public void close() {
        try { if (manager!=null) manager.getClass().getMethod("unregisterListener").invoke(manager); }
        catch (Exception | LinkageError ignored) {}
        try { if (car!=null) car.getClass().getMethod("disconnect").invoke(car); }
        catch (Exception | LinkageError ignored) {}
        car=manager=listener=null;
    }
}

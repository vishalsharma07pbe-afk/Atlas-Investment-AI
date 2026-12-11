package com.trading.market;
import java.time.LocalDate;
import java.time.temporal.ChronoUnit;
import java.util.*;

/** CO-01 growth line: public NAV values only, indexed to 100 at the start of the longest
 * available window (up to 5 years), one point a week, plus the same indexing of the
 * similar-funds median when enough similar funds cover the same weeks.
 * Nothing is estimated: a point is always the latest real NAV on or before its date,
 * and a gap over 14 days, or under a year of history, gives "not enough history yet".
 * No holding, amount, account or portfolio value is read here. */
final class FundGrowthLine {
  private FundGrowthLine(){}
  record Obs(LocalDate date,double nav){}
  static final int MAX_YEARS=5;
  static final int MAX_GAP_DAYS=14;
  static final int STEP_DAYS=7;
  static final int MIN_SPAN_DAYS=364;
  static final int MIN_PEERS=FundSimilarComparison.MINIMUM_COHORT-1;
  static final String LABEL="Past results only";
  static final String NOT_ENOUGH="Not enough history yet";

  static Map<String,Object> unavailable(){
    return Map.of("status","NOT_ENOUGH_HISTORY","label",LABEL,"text",NOT_ENOUGH);
  }

  /** The first and last date of the window the fund would be drawn over, or null. */
  static LocalDate[] window(List<Obs> fund,LocalDate today){
    if(fund==null||fund.isEmpty())return null;
    LocalDate end=fund.getLast().date(),prior=null;
    if(end.isAfter(today)||end.isBefore(today.minusDays(7)))return null;
    LocalDate earliest=end.minusYears(MAX_YEARS);
    LocalDate base=null;Obs last=null;
    for(Obs o:fund){
      if(!Double.isFinite(o.nav())||o.nav()<=0||o.date().isAfter(end)||prior!=null&&!o.date().isAfter(prior))return null;
      if(!o.date().isBefore(earliest)){
        if(base==null)base=o.date();
        else if(ChronoUnit.DAYS.between(prior,o.date())>MAX_GAP_DAYS)return null;
      }
      prior=o.date();
    }
    if(base==null||ChronoUnit.DAYS.between(base,end)<MIN_SPAN_DAYS)return null;
    return new LocalDate[]{base,end};
  }

  static List<LocalDate> grid(LocalDate base,LocalDate end){
    List<LocalDate> dates=new ArrayList<>();
    for(LocalDate d=base;!d.isAfter(end);d=d.plusDays(STEP_DAYS))dates.add(d);
    if(!dates.getLast().equals(end))dates.add(end);
    return dates;
  }

  /** Latest observation on or before the date and within the gap limit, else null. */
  private static Obs at(List<Obs> sorted,LocalDate date){
    int lo=0,hi=sorted.size()-1,found=-1;
    while(lo<=hi){int mid=(lo+hi)>>>1;if(!sorted.get(mid).date().isAfter(date)){found=mid;lo=mid+1;}else hi=mid-1;}
    if(found<0)return null;
    Obs o=sorted.get(found);
    return ChronoUnit.DAYS.between(o.date(),date)>MAX_GAP_DAYS||!Double.isFinite(o.nav())||o.nav()<=0?null:o;
  }

  private static double[] indexed(List<Obs> sorted,List<LocalDate> dates){
    Obs base=at(sorted,dates.getFirst());
    if(base==null)return null;
    double[] out=new double[dates.size()];
    for(int i=0;i<out.length;i++){
      Obs o=at(sorted,dates.get(i));
      if(o==null)return null;
      out[i]=Math.round(o.nav()/base.nav()*10000.0)/100.0;
    }
    return out;
  }

  static boolean peerCovers(List<Obs> peer,List<LocalDate> dates){
    return peer!=null&&indexed(peer,dates)!=null&&peer.getLast().date().isAfter(dates.getLast().minusDays(MAX_GAP_DAYS+1));
  }

  static Map<String,Object> build(List<Obs> fund,Map<Long,List<Obs>> peers,LocalDate today){
    LocalDate[] w=window(fund,today);
    if(w==null)return unavailable();
    List<LocalDate> dates=grid(w[0],w[1]);
    double[] own=indexed(fund,dates);
    if(own==null)return unavailable();
    List<double[]> series=new ArrayList<>();
    if(peers!=null)for(var e:new TreeMap<>(peers).values()){
      if(!peerCovers(e,dates))continue;
      series.add(indexed(e,dates));
    }
    Map<String,Object> out=new LinkedHashMap<>();
    out.put("status","AVAILABLE");out.put("label",LABEL);
    out.put("start_date",dates.getFirst().toString());out.put("end_date",dates.getLast().toString());
    out.put("years",Math.round(ChronoUnit.DAYS.between(w[0],w[1])/365.2425*10)/10.0);
    out.put("dates",dates.stream().map(LocalDate::toString).toList());
    out.put("fund",Arrays.stream(own).boxed().toList());
    if(series.size()>=MIN_PEERS){
      List<Double> median=new ArrayList<>();
      for(int i=0;i<dates.size();i++){
        double[] v=new double[series.size()];
        for(int k=0;k<v.length;k++)v[k]=series.get(k)[i];
        Arrays.sort(v);
        int n=v.length;
        median.add(Math.round((n%2==0?(v[n/2-1]+v[n/2])/2:v[n/2])*100.0)/100.0);
      }
      out.put("similar_median",median);out.put("similar_count",series.size());
    }else{
      out.put("similar_median_note","Not enough similar funds with the same history to draw their middle line.");
    }
    return out;
  }
}

package com.trading.market;

import java.util.*;

/** Chronological holdout of a fixed candidate family, conditional on today's holdings. */
final class PortfolioAllocationValidation {
  private PortfolioAllocationValidation(){}
  private static final List<String> KINDS=List.of("CURRENT_WEIGHTS","HALFWAY_TO_EQUAL","EQUAL_WEIGHTS");
  private static final double EPS=1e-9;
  static final String OPTIMIZED="BOUNDED_EARLIER_SAMPLE_MIN_VARIANCE";
  static final double MAX_TURNOVER=.25;

  /** Deterministic long-only coordinate search on the earlier sample only.
   * No new identities, leverage, or increase in the largest current weight.
   * Fixed 25% one-way turnover cap is illustrative, not an owner mandate.
   * This is a bounded search, not a claim of a globally optimal portfolio. */
  static double[] optimized(double[] current,double[][] observations){
    int n=current.length,split=(int)Math.floor(observations.length*2.0/3.0);
    if(n<2||n>12||split<30||observations.length-split<15)return null;
    double cap=Arrays.stream(current).max().orElseThrow();
    if(!Double.isFinite(cap)||Math.abs(Arrays.stream(current).sum()-1)>EPS||
        Arrays.stream(current).anyMatch(w->!Double.isFinite(w)||w<0))return null;
    double[] means=new double[n];
    for(int k=0;k<split;k++){
      if(observations[k].length!=n)return null;
      for(int j=0;j<n;j++){
        if(!Double.isFinite(observations[k][j]))return null;
        means[j]+=observations[k][j]/split;
      }
    }
    double[][] covariance=new double[n][n];
    for(int i=0;i<n;i++)for(int j=0;j<n;j++){
      for(int k=0;k<split;k++)covariance[i][j]+=
          (observations[k][i]-means[i])*(observations[k][j]-means[j])/(split-1);
      if(!Double.isFinite(covariance[i][j]))return null;
    }
    double[] w=current.clone();
    for(double step:new double[]{.01,.0025,.0005}){
      for(int pass=0;pass<1000;pass++){
        double[] gradient=new double[n];
        for(int i=0;i<n;i++)for(int j=0;j<n;j++)gradient[i]+=covariance[i][j]*w[j];
        double best=-1e-15;int from=-1,to=-1;double move=0;
        for(int i=0;i<n;i++)for(int j=0;j<n;j++)if(i!=j){
          double size=Math.min(step,Math.min(w[i],cap-w[j]));
          if(size<=EPS)continue;
          double turnover=0;
          for(int z=0;z<n;z++)turnover+=Math.abs(w[z]+(z==j?size:z==i?-size:0)-current[z])/2;
          if(turnover>MAX_TURNOVER+EPS)continue;
          double delta=2*size*(gradient[j]-gradient[i])+size*size*
              (covariance[i][i]+covariance[j][j]-2*covariance[i][j]);
          if(delta<best){best=delta;from=i;to=j;move=size;}
        }
        if(from<0)break;
        w[from]-=move;w[to]+=move;
      }
    }
    if(Arrays.stream(w).anyMatch(v->v<0||v>cap+EPS)||
        Math.abs(Arrays.stream(w).sum()-1)>EPS)return null;
    return w;
  }
  record Metric(String kind,double selectionVolatilityPercent,double holdoutVolatilityPercent,
      double holdoutMeanPercent,double holdoutGrossReturnPercent,
      double holdoutAfterStressTurnoverPercent,double oneWayTurnoverPercent){}
  static Map<String,Object> assess(double[] current,double[][] observations,List<PortfolioEquityCorrelation.Interval> dates){
    var out=new LinkedHashMap<String,Object>();
    out.put("notice","Chronological holdout conditional on today's recorded holdings and weights, not a point-in-time backtest. Candidate selected only by earlier sample volatility and frozen for later observations. The bounded search uses earlier covariance, at most 25% one-way turnover and no increase in the largest current weight. Per-interval statistics and compounded holdout paths. Stress return deducts a one-time illustrative 100 bps per side on initial turnover; ongoing rebalancing friction, actual charges and taxes are excluded. No annualization or future performance claim.");
    out.put("metrics",List.of());
    // Fixed split, no tuning on the holdout. At least 30 selection and 15 later observations.
    int n=observations.length,split=(int)Math.floor(n*2.0/3.0);
    if(split<30||n-split<15){
      out.put("status","INSUFFICIENT_HOLDOUT_HISTORY");return out;
    }
    List<Metric> metrics=new ArrayList<>();
    double[] candidate=optimized(current,observations);
    for(int i=0;i<KINDS.size()+(candidate==null?0:1);i++){
      double blend=i/2.0;
      double[] returns=new double[n];
      double turnover=0;
      for(int j=0;j<current.length;j++){
        double weight=i==KINDS.size()?candidate[j]:current[j]*(1-blend)+blend/current.length;
        turnover+=Math.abs(weight-current[j])/2;
        for(int k=0;k<n;k++)returns[k]+=weight*observations[k][j];
      }
      double growth=1;
      for(int k=split;k<n;k++)growth*=1+returns[k];
      // Illustrative one-time 100 bps on both sale and purchase notionals.
      // Constant weights still assume frictionless subsequent maintenance.
      double stressed=growth*(1-.02*turnover);
      if(!Double.isFinite(growth)||growth<=0||!Double.isFinite(stressed)||stressed<=0){
        out.put("status","INVALID_HOLDOUT_STATISTICS");return out;
      }
      double selection=volatility(returns,0,split);
      double holdout=volatility(returns,split,n);
      double mean=mean(returns,split,n)*100;
      if(!Double.isFinite(selection)||!Double.isFinite(holdout)||!Double.isFinite(mean)){
        out.put("status","INVALID_HOLDOUT_STATISTICS");return out;
      }
      metrics.add(new Metric(i==KINDS.size()?OPTIMIZED:KINDS.get(i),selection,holdout,mean,
        100*(growth-1),100*(stressed-1),100*turnover));
    }
    // Deterministic conservative tie handling: current, partial, equal.
    Metric selected=metrics.getFirst();
    for(Metric m:metrics)if(m.selectionVolatilityPercent()<selected.selectionVolatilityPercent()-EPS)selected=m;
    Metric baseline=metrics.getFirst();
    double delta=selected.holdoutVolatilityPercent()-baseline.holdoutVolatilityPercent();
    out.put("status","CONDITIONAL_HOLDOUT_AVAILABLE");
    out.put("selection_count",split);out.put("holdout_count",n-split);
    out.put("selection_from",dates.getFirst().start().toString());
    out.put("selection_through",dates.get(split-1).end().toString());
    out.put("holdout_from",dates.get(split).start().toString());
    out.put("holdout_through",dates.getLast().end().toString());
    out.put("selected_kind",selected.kind());out.put("holdout_volatility_difference_pp",delta);
    out.put("comparison",selected.kind().equals(KINDS.getFirst())?"BASELINE_SELECTED":
      delta < -EPS?"LOWER_OBSERVED_HOLDOUT_VARIABILITY":delta>EPS?"HIGHER_OBSERVED_HOLDOUT_VARIABILITY":"SIMILAR_OBSERVED_HOLDOUT_VARIABILITY");
    out.put("metrics",metrics);
    return out;
  }
  private static double mean(double[] values,int start,int end){
    double sum=0;for(int i=start;i<end;i++)sum+=values[i];return sum/(end-start);
  }
  private static double volatility(double[] values,int start,int end){
    double mean=mean(values,start,end),sum=0;
    for(int i=start;i<end;i++){double d=values[i]-mean;sum+=d*d;}
    return Math.sqrt(sum/(end-start-1))*100;
  }
}

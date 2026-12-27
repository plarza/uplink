// UTX research encoder and reference decoder. One table set is shared by the whole bank.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <stdint.h>
#include <pthread.h>
#include <time.h>
typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef uint64_t u64; typedef int32_t i32; typedef int16_t i16;
#define MIN(a,b) ((a)<(b)?(a):(b))
#define MAX(a,b) ((a)>(b)?(a):(b))
static double P[32]; // tunables
enum {LAM,DCF,LA,LP,CQ,CA,AQS,AQM,DL1,NOISE,DBK,AQL,CRQ,PBIAS,GAB,HYS};
static double now(){struct timespec t;clock_gettime(CLOCK_MONOTONIC,&t);return t.tv_sec+t.tv_nsec*1e-9;}
// transform types: 0 4x4x4, 1 8x8, 2 16x8, 3 8x16, 4 16x16, 5 32x32
#define NT 6
static const int TW[NT]={8,8,16,8,16,32},TH[NT]={8,8,8,16,16,32};
static u16 scan[NT][1024]; static float freq[NT][1024]; static u8 band[NT][1024];
static float C4[16],C8[64],C16[256],C32[1024];
static void basis(float*c,int n){for(int k=0;k<n;k++)for(int x=0;x<n;x++)c[k*n+x]=(k?sqrt(2./n):sqrt(1./n))*cos(M_PI*(2*x+1)*k/(2*n));}
static const float*B(int n){return n==4?C4:n==8?C8:n==16?C16:C32;}
// contexts
#define NB 8
#define NM 11
#define ND 3
#define CC(pl,t,d,b,m) ((((pl)*NT+(t))*ND+(d))*NB+(b))*NM+(m)
#define NCOEF (2*NT*ND*NB*NM)
enum {XCOEF=0,XLAST=NCOEF,XEOB=XLAST+2*NT*NB,XEM=XEOB+3*NT*8,XDC=XEM+2*12,XPART=XDC+3*8,XAQ=XPART+9,XCFL=XAQ+3,XLP=XCFL+6,XCELL=XLP+80,NCTX=XCELL+9};
#define KS 8
static int nk=1,tabgen=1;static u32 cntk[KS][NCTX][16]; static float costk[KS][NCTX][16]; static u16 fqk[KS][NCTX][16];
static __thread float (*cost)[16];
static pthread_mutex_t mu=PTHREAD_MUTEX_INITIALIZER;
static int bl(u32 v){return v?32-__builtin_clz(v):0;}
static const u8 MQ[64]={0,1,2,3,4,5,5,6,6,7,7,7,8,8,8,8,8,9,9,9,9,9,9,9,9,9,9,9,10};
static inline int mq(int m){return m>28?10:MQ[m];}
static void init(){
 basis(C4,4);basis(C8,8);basis(C16,16);basis(C32,32);
 for(int t=0;t<NT;t++){int w=TW[t],h=TH[t],n=w*h;u32 key[1024];
  for(int y=0;y<h;y++)for(int x=0;x<w;x++){int fx=x*(32/w),fy=y*(32/h);
   if(t==0&&(x>1||y>1)){fx=(x>>1)*8+(x&1)*3;fy=(y>>1)*8+(y&1)*3;}
   int K=fx*fx+fy*fy,p=y*w+x;freq[t][p]=sqrt(K)/4;key[p]=(u32)(x+y)<<16|(h-1-y); /* by diagonals, so that a decoder can weigh a whole one at once */
   band[t][p]=K<18?0:K<41?1:K<100?2:K<207?3:K<369?4:K<615?5:K<1024?6:7;}
  for(int i=0;i<n;i++)scan[t][i]=i;
  for(int i=1;i<n;i++){u16 v=scan[t][i];int j=i;while(j&&key[scan[t][j-1]]>key[v]){scan[t][j]=scan[t][j-1];j--;}scan[t][j]=v;}
 }
}
static void fdct(const float*s,int ss,float*o,int t){
 int w=TW[t],h=TH[t];
 if(t==0){for(int j=0;j<2;j++)for(int i=0;i<2;i++){float a[16];for(int v=0;v<4;v++)for(int x=0;x<4;x++){float z=0;for(int y=0;y<4;y++)z+=C4[v*4+y]*s[(j*4+y)*ss+i*4+x];a[v*4+x]=z;}
   for(int v=0;v<4;v++)for(int u=0;u<4;u++){float z=0;for(int x=0;x<4;x++)z+=C4[u*4+x]*a[v*4+x];o[(v*2+j)*8+u*2+i]=z;}}
  float a=o[0],b=o[1],c=o[8],d=o[9];o[0]=(a+b+c+d)/2;o[1]=(a-b+c-d)/2;o[8]=(a+b-c-d)/2;o[9]=(a-b-c+d)/2;return;}
 float a[1024];const float*bw=B(w),*bh=B(h);
 for(int v=0;v<h;v++){float r[32]={0};for(int y=0;y<h;y++){float k=bh[v*h+y];const float*p=s+y*ss;for(int x=0;x<w;x++)r[x]+=k*p[x];}memcpy(a+v*w,r,w*4);}
 for(int v=0;v<h;v++)for(int u=0;u<w;u++){float z=0;for(int x=0;x<w;x++)z+=bw[u*w+x]*a[v*w+x];o[v*w+u]=z;}
}
static void idct(const float*c,float*o,int os,int t){
 int w=TW[t],h=TH[t];
 if(t==0){float q[64];memcpy(q,c,256);float a=c[0],b=c[1],d=c[8],e=c[9];q[0]=(a+b+d+e)/2;q[1]=(a-b+d-e)/2;q[8]=(a+b-d-e)/2;q[9]=(a-b-d+e)/2;
  for(int j=0;j<2;j++)for(int i=0;i<2;i++){float m[16];for(int v=0;v<4;v++)for(int x=0;x<4;x++){float z=0;for(int u=0;u<4;u++)z+=C4[u*4+x]*q[(v*2+j)*8+u*2+i];m[v*4+x]=z;}
   for(int y=0;y<4;y++)for(int x=0;x<4;x++){float z=0;for(int v=0;v<4;v++)z+=C4[v*4+y]*m[v*4+x];o[(j*4+y)*os+i*4+x]=z;}}return;}
 float a[1024];const float*bw=B(w),*bh=B(h);
 for(int v=0;v<h;v++){float r[32]={0};for(int u=0;u<w;u++){float k=c[v*w+u];if(k)for(int x=0;x<w;x++)r[x]+=k*bw[u*w+x];}memcpy(a+v*w,r,w*4);}
 for(int y=0;y<h;y++){float r[32]={0};for(int v=0;v<h;v++){float k=bh[v*h+y];for(int x=0;x<w;x++)r[x]+=k*a[v*w+x];}memcpy(o+y*os,r,w*4);}
}
typedef struct{int w,h,pw,ph,cw,ch,qi;float q;float*src[3],*rec[3];
 i32*mean[3];u8*dens[3];signed char*aq,*alpha[2];u8*type; // per 8x8 cell; type 255 = covered by earlier block
 i16*lev[3];float*smean[3];
 u32*sy;int ns,cs;u32*rb;int nr,cr;double rbits;int stat;int grain[8];double gs[8];u32 gn[8];}Im;
static float stepf(const Im*m,int pl,int t,int i){float f=freq[t][i];float s=m->q*(1+P[LA]*powf(f/8,P[LP]));if(pl)s=m->q*P[CQ]*(1+P[CA]*f/8);return s;}
static float stq[3][NT][1024];
static void steps(){Im m;m.q=1;for(int p=0;p<3;p++)for(int t=0;t<NT;t++)for(int i=0;i<TW[t]*TH[t];i++)stq[p][t][i]=stepf(&m,p>0,t,i)*(p==2?P[CRQ]:1);}
static inline float aqm(int k){return exp2f(k*.25f);}
static u16 DS[3][NT],SX[3][NT],SY[3][NT],GR[3];static const u16 F8[8]={256,279,304,332,362,395,431,470};
static inline int sc_(int d,int e){return (int)(((u64)d*F8[e&7]<<(e>>3))>>16);}
static inline int dcstep(const Im*m,int pl,int t,int k){return MAX(1,sc_(DS[pl][t],m->qi+2*k));}
static void isteps(){for(int p=0;p<3;p++){float cq=p?P[CQ]*(p==2?P[CRQ]:1):1;GR[p]=lrintf(8*cq*64);for(int t=0;t<NT;t++){float r=sqrtf(TW[t]*TH[t]);DS[p][t]=lrintf(P[DCF]*(p?P[CQ]:1)*64/r*64);SX[p][t]=lrintf(stq[p][t][1]*64*1.2732f/r*64);SY[p][t]=lrintf(stq[p][t][TW[t]]*64*1.2732f/r*64);}}}
static inline void sym(Im*m,int c,int s){if(m->ns==m->cs)m->sy=realloc(m->sy,(m->cs=m->cs*2+1024)*4);m->sy[m->ns++]=c<<4|s;}
static inline void raw(Im*m,u32 v,int n){if(!n)return;if(m->nr==m->cr)m->rb=realloc(m->rb,(m->cr=m->cr*2+1024)*4);m->rb[m->nr++]=v<<5|n;m->rbits+=n;}
static inline int tok(int v,int*n,int*x){if(v<12){*n=0;*x=0;return v;}if(v<14){*n=1;*x=v-12;return 12;}if(v<18){*n=2;*x=v-14;return 13;}if(v<34){*n=4;*x=v-18;return 14;}*n=12;*x=MIN(v-34,4095);return 15;}
static const float TB[16]={0,1,1,1,1,1,1,1,1,1,1,1,2,3,5,13};
static inline int mctx(const u8*a,int w,int h,int x,int y){ // a = min(|lev|,15), padded stride 34
 const u8*p=a+y*34+x;return 2*(p[1]+p[34])+p[35]+p[2]+p[68];}
static int predmean(Im*m,int pl,int cx,int cy,int t,int*g){
 int nw=TW[t]/8,nh=TH[t]/8,s=m->cw;i32*M=m->mean[pl];
 if(!cx&&!cy){*g=7;return pl?0:128*64;}
 int L=0,T=0,C;
 if(cx){for(int i=0;i<nh;i++)L+=M[(cy+i)*s+cx-1];L/=nh;}
 if(cy){for(int i=0;i<nw;i++)T+=M[(cy-1)*s+cx+i];T/=nw;}
 if(!cx)L=T;if(!cy)T=L;C=cx&&cy?M[(cy-1)*s+cx-1]:(L+T)/2;
 int d=abs(L-C)+abs(T-C);*g=MIN(6,bl(d/MAX(1,sc_(GR[pl],m->qi))));
 int e=L+T-C,lo=MIN(L,T),hi=MAX(L,T);if(e<lo)e=lo;if(e>hi)e=hi;return (e*2+L+T)/4;
}
static int densctx(Im*m,int pl,int cx,int cy){int a=cx?m->dens[pl][cy*m->cw+cx-1]:255,b=cy?m->dens[pl][(cy-1)*m->cw+cx]:255;if(a==255)a=b;if(b==255)b=a;return a==255?7:MIN(6,(a+b+1)/2);}
static int VAR=0;static inline int rc(int run,int dd){return VAR==0?dd:VAR==1?(run>=40?2:run>=14?1:0):(run>=56?2:run>=24?1:0);}
static inline int dc3(int d){return d>=6?2:d>=4?1:0;}
static float eobcost(int pl,int t,int d,int e){int b=bl(e);float c=cost[XEOB+(pl*NT+t)*8+d][b];if(b>1){int top=b>2?(e>>(b-3))&3:e&1;c+=cost[XEM+(pl?1:0)*12+b][top]+MAX(0,b-3);}return c;}
typedef struct{int cx,cy,t;int eob[3];i16 lv[3][1024];}Blk;
// choose levels for one plane; returns J in squared step units
static float rdoq(Im*m,int pl,int t,int k,const float*c,const u8*luma,const u8*cb,int d,i16*lv,int*eob,u8*mag){
 int w=TW[t],h=TH[t],n=w*h;const u16*sc=scan[t];const float*st=stq[pl][t];float is=1/(m->q*aqm(k));float lam=P[LAM];
 memset(mag,0,34*34);memset(lv,0,n*2);
 static __thread float a[1024];double base=0;int hi=0;
 for(int i=1;i<n;i++){int p=sc[i];float v=c[p]*is/st[p];a[i]=v;base+=v*v;if(fabsf(v)>.5f)hi=i;}
 float J0=base+lam*eobcost(pl,t,d,0);*eob=0;if(!hi)return J0;
 float J=1e30,tail=0;for(int i=hi+1;i<n;i++)tail+=a[i]*a[i];
 int run=0;int beob=0;int pb=pl>0,dd=dc3(d);
 // tail = distortion if everything above i is zero
 for(int i=hi;i>=1;i--){
  int p=sc[i],x=p%w,y=p/w;float v=fabsf(a[i]);int r=(int)(v+.5f);
  int mm=0;if(luma){mm=MIN(2,luma[y*34+x]);if(cb)mm+=2*MIN(3,cb[y*34+x]);}
  int b=band[t][p];float jc=1e30;int lc=0;
  if(J<1e29){int cc=XCOEF+CC(pb,t,rc(run,dd),b,mq(mctx(mag,w,h,x,y)+mm));
   for(int q=r;q>=MAX(0,r-1)||q==0;q--){if(q<0)break;int nn,xx;int tk=tok(q,&nn,&xx);float D=(v-q)*(v-q)+lam*(cost[cc][tk]+TB[tk]);if(D<jc){jc=D;lc=q;}if(q==0)break;if(q==r-1&&q>1)q=1;}
   jc+=J;}
  if(r>=1){float js=1e30;int ls=1;int lx=XLAST+(pb*NT+t)*NB+b;for(int q=r;q>=MAX(1,r-1);q--){int nn,xx;int tk=tok(q,&nn,&xx);float D=(v-q)*(v-q)+lam*(cost[lx][tk]+TB[tk]);if(D<js){js=D;ls=q;}}
   js+=tail+lam*eobcost(pl,t,d,i+1);
   if(js<jc){jc=js;lc=ls;beob=i+1;for(int z=i+1;z<=hi;z++){int pp=sc[z];mag[(pp/w)*34+pp%w]=0;lv[pp]=0;}}}
  J=jc;mag[y*34+x]=MIN(lc,15);run=beob==i+1?MIN(lc,3)*16:(run*7+MIN(lc,3)*16+4)>>3;lv[p]=a[i]<0?-lc:lc;tail+=v*v;
 }
 if(J>=J0||!beob){memset(mag,0,34*34);memset(lv,0,n*2);return J0;}
 *eob=beob;return J;
}
static inline float al(int a){return a*.125f;}
// analyse a block: transforms, quantises. returns J including mode-independent costs
static double trial_(Im*m,int cx,int cy,int t,Blk*b,int final){
 int w=TW[t],h=TH[t],i0=cy*m->cw+cx;int k=m->aq[i0];b->cx=cx;b->cy=cy;b->t=t;double J=0;int jump=0;float c[3][1024];u8 mag[3][34*34];
 float kk=aqm(k);
 for(int pl=0;pl<3;pl++){
  fdct(m->src[pl]+cy*8*m->pw+cx*8,m->pw,c[pl],t);
  if(pl){float a=al(m->alpha[pl-1][i0]);if(a)for(int i=1;i<w*h;i++)if(b->lv[0][i])c[pl][i]-=a*b->lv[0][i]*stq[0][t][i]*m->q*kk;}
  int d=densctx(m,pl,cx,cy);
  double j=rdoq(m,pl,t,k,c[pl],pl?mag[0]:0,pl==2?mag[1]:0,d,b->lv[pl],&b->eob[pl],mag[pl]);
  if(final&&!pl&&b->eob[0]>1)for(int i=1;i<w*h;i++)if(!b->lv[0][i]){float v=c[0][i]/(m->q*kk*stq[0][t][i]);int bb=band[t][i];m->gs[bb]+=MIN(v*v,.36f);m->gn[bb]++;}
  int g;int pr;{i32*s=m->mean[pl];int p=predmean(m,pl,cx,cy,t,&g);pr=p;(void)s;}
  if(pl)pr+=(m->alpha[pl-1][i0]*jump)>>3; // colour follows brightness here as it does when written
  int mean=lrintf(c[pl][0]*64/sqrtf(w*h));int ds=dcstep(m,pl,t,k);int r=abs((mean-pr+(mean>pr?ds/2:-ds/2))/ds);if(!pl)jump=mean>pr?r*ds:-r*ds;int nn,xx;int tk=tok(r,&nn,&xx);
  j+=P[LAM]*(cost[XDC+pl*8+g][tk]+TB[tk]);if(r>3500)j+=1e12; // a jump this big in steps this small does not fit the number format
  J+=j*kk*kk*(pl?1:1);
  int de=MIN(7,bl(b->eob[pl]*64/(w*h)+(b->eob[pl]>0)));
  for(int y=0;y<h/8;y++)for(int x=0;x<w/8;x++){int q=i0+y*m->cw+x;m->dens[pl][q]=de;m->mean[pl][q]=lrintf(m->smean[pl][q]*64);}
 }
 return J;
}
static double trial(Im*m,int cx,int cy,int t,Blk*b){return trial_(m,cx,cy,t,b,0);}
static void setcell(Im*m,int cx,int cy,int n,int k,int a,int b){for(int y=0;y<n&&cy+y<m->ch;y++)for(int x=0;x<n&&cx+x<m->cw;x++){int i=(cy+y)*m->cw+cx+x;m->aq[i]=k;m->alpha[0][i]=a;m->alpha[1][i]=b;}}
static void emitlev(Im*m,Blk*b,int pl,u8*mag,const u8*luma,const u8*cb){
 int t=b->t,w=TW[t],h=TH[t],d=densctx(m,pl,b->cx,b->cy),e=b->eob[pl],n=bl(e),pb=pl>0,dd=dc3(d);
 sym(m,XEOB+(pl*NT+t)*8+d,n);if(n>1){int top=n>2?(e>>(n-3))&3:e&1;sym(m,XEM+pb*12+n,top);if(n>3)raw(m,e&((1<<(n-3))-1),n-3);}
 memset(mag,0,34*34);int run=0;
 for(int i=e-1;i>=1;i--){int p=scan[t][i],x=p%w,y=p/w;int v=b->lv[pl][p],a=abs(v);int c;
  if(i==e-1)c=XLAST+(pb*NT+t)*NB+band[t][p];
  else{int mm=0;if(luma){mm=MIN(2,luma[y*34+x]);if(cb)mm+=2*MIN(3,cb[y*34+x]);}c=XCOEF+CC(pb,t,rc(run,dd),band[t][p],mq(mctx(mag,w,h,x,y)+mm));}
  int nn,xx;int tk=tok(a,&nn,&xx);sym(m,c,tk);if(a){raw(m,xx,nn);raw(m,v<0,1);}mag[y*34+x]=MIN(a,15);run=i==e-1?MIN(a,3)*16:(run*7+MIN(a,3)*16+4)>>3;}
}
static float coin[2048];
static float RB(int a){return a==1?1-P[DL1]:a;}
static void recon(Im*m,Blk*b,int*dcm){ // dcm mean*64
 int t=b->t,w=TW[t],h=TH[t],i0=b->cy*m->cw+b->cx,k=m->aq[i0];float kk=m->q*aqm(k);float c[3][1024];
 for(int pl=0;pl<3;pl++){memset(c[pl],0,w*h*4);
  if(b->eob[pl])for(int i=1;i<b->eob[pl];i++){int p=scan[t][i],v=b->lv[pl][p];if(v)c[pl][p]=(v<0?-1:1)*RB(abs(v))*stq[pl][t][p]*kk;}
  if(pl){float a=al(m->alpha[pl-1][i0]);if(a)for(int i=1;i<w*h;i++)c[pl][i]+=a*b->lv[0][i]*stq[0][t][i]*kk;}
  if(!pl&&b->eob[0]>1){int fr=(i0*37)&1023;for(int i=1;i<w*h;i++)if(!b->lv[0][i])c[0][i]=m->grain[band[t][i]]*coin[fr+i]*stq[0][t][i]*kk;}
  c[pl][0]=dcm[pl]*sqrtf(w*h)/64;
  idct(c[pl],m->rec[pl]+b->cy*8*m->pw+b->cx*8,m->pw,t);
 }
}
static void cells(Im*m,Blk*b,int pl,int mean){ // integer slope from first two AC levels
 int t=b->t,w=TW[t],h=TH[t],nw=w/8,nh=h/8,i0=b->cy*m->cw+b->cx;
 int e=b->eob[pl];int de=MIN(7,bl(e*64/(w*h)+(e>0)));int k=m->aq[i0];
 int gx=0,gy=0;if(nw>1)gx=b->lv[pl][1];if(nh>1)gy=b->lv[pl][w];
 int sx=sc_(SX[pl][t],m->qi+2*k),sy=sc_(SY[pl][t],m->qi+2*k);
 for(int y=0;y<nh;y++)for(int x=0;x<nw;x++){int q=i0+y*m->cw+x;m->dens[pl][q]=de;m->mean[pl][q]=mean+gx*sx*(nw-1-2*x)/nw+gy*sy*(nh-1-2*y)/nh;}
}
static void emitblk(Im*m,Blk*b){
 u8 mag[3][34*34];int t=b->t,i0=b->cy*m->cw+b->cx,k=m->aq[i0];int dcm[3],lr=0;
 for(int pl=0;pl<3;pl++){int g,pr=predmean(m,pl,b->cx,b->cy,t,&g);if(pl)pr+=(m->alpha[pl-1][i0]*lr)>>3;
  int ds=dcstep(m,pl,t,k);double s=0;for(int y=0;y<TH[t]/8;y++)for(int x=0;x<TW[t]/8;x++)s+=m->smean[pl][i0+y*m->cw+x];
  int mean=lrint(s*64/(TW[t]*TH[t]/64));int df=mean-pr;int r=df>=0?(df+ds/2)/ds:-((-df+ds/2)/ds);if(abs(r)>4129){fprintf(stderr,"block mean out of range\n");exit(4);}
  int nn,xx,tk=tok(abs(r),&nn,&xx);sym(m,XDC+pl*8+g,tk);if(r){raw(m,xx,nn);raw(m,r<0,1);}
  dcm[pl]=pr+r*ds;if(!pl)lr=r*ds;
  emitlev(m,b,pl,mag[pl],pl?mag[0]:0,pl==2?mag[1]:0);
  cells(m,b,pl,dcm[pl]);}
 recon(m,b,dcm);
 for(int y=0;y<TH[t]/8;y++)for(int x=0;x<TW[t]/8;x++)m->type[i0+y*m->cw+x]=(x?0:1)|(y?0:2);
}
static int fits(Im*m,int cx,int cy,int nw,int nh){return cx+nw<=m->cw&&cy+nh<=m->ch;}
static float pc(int l,int c,int s){return P[LAM]*cost[XPART+l*3+c][s];}
static void encode(Im*m,int stat){
 // activity for adaptive quantisation and chroma fit
 int cw=m->cw,ch=m->ch;
 float*act=malloc(cw*ch*4);
 for(int cy=0;cy<ch;cy++)for(int cx=0;cx<cw;cx++){const float*p=m->src[0]+cy*8*m->pw+cx*8;float mn=1e9;
  for(int q=0;q<4;q++){float s=0,ss=0;for(int y=0;y<4;y++)for(int x=0;x<4;x++){float v=p[((q>>1)*4+y)*m->pw+(q&1)*4+x];s+=v;ss+=v*v;}float v=ss/16-s*s/256;mn=MIN(mn,v);} act[cy*cw+cx]=log2f(mn+4);
  for(int pl=0;pl<3;pl++){float s=0;const float*z=m->src[pl]+cy*8*m->pw+cx*8;for(int y=0;y<8;y++)for(int x=0;x<8;x++)s+=z[y*m->pw+x];m->smean[pl][cy*cw+cx]=s/64;}}
 static __thread Blk bs[64];
 int pk=0,pa[2]={0,0};double lam=P[LAM];
 for(int sy=0;sy<ch;sy+=4)for(int sx=0;sx<cw;sx+=4){
  int K[5],A[5][2];
  for(int q=0;q<5;q++){int x0=sx+(q<4?(q&1)*2:0),y0=sy+(q<4?(q>>1)*2:0),n=q<4?2:4;double s=0;int c=0;double ly=0,lb=0,lr=0;
   for(int y=y0;y<MIN(y0+n,ch);y++)for(int x=x0;x<MIN(x0+n,cw);x++){s+=act[y*cw+x];c++;
    float my=m->smean[0][y*cw+x],mb=m->smean[1][y*cw+x],mr=m->smean[2][y*cw+x];
    for(int j=0;j<8;j++)for(int i=0;i<8;i++){int o=(y*8+j)*m->pw+x*8+i;float a=m->src[0][o]-my;ly+=a*a;lb+=a*(m->src[1][o]-mb);lr+=a*(m->src[2][o]-mr);}}
   if(!c){K[q]=0;A[q][0]=A[q][1]=0;continue;}
   {double mm=0;int cc=0;for(int y=y0;y<MIN(y0+n,ch);y++)for(int x=x0;x<MIN(x0+n,cw);x++)mm+=m->smean[0][y*cw+x],cc++;double kf=P[AQS]*(s/c-P[AQM])+P[AQL]*(mm/cc-96)/64;K[q]=lrintf(kf);K[q]=MAX(-2,MIN(5,K[q]));}
   for(int j=0;j<2;j++){double g=(j?lr:lb)/(ly+64);int v=lrint(g*8);A[q][j]=MAX(-15,MIN(15,v));}}
  for(int q=0;q<4;q++){setcell(m,sx+(q&1)*2,sy+(q>>1)*2,2,K[q],A[q][0],A[q][1]);}
  double J4=0;int ch16[4]={0},ch8[4][4]={{0}};
  for(int q=0;q<4;q++){int x=sx+(q&1)*2,y=sy+(q>>1)*2;if(x>=cw||y>=ch)continue;
   double b8=0;for(int z=0;z<4;z++){int xx=x+(z&1),yy=y+(z>>1);if(xx>=cw||yy>=ch)continue;double a=trial(m,xx,yy,0,bs+0)+pc(2,1,1),b=trial(m,xx,yy,1,bs+0)+pc(2,1,0);ch8[q][z]=a<b?0:1;if(a<b){trial(m,xx,yy,0,bs);}b8+=MIN(a,b);}
   double best=b8+pc(1,1,0);ch16[q]=0;
   if(fits(m,x,y,2,2)){
    double a=trial(m,x,y,2,bs)+trial(m,x,y+1,2,bs)+pc(1,1,2);if(a<best){best=a;ch16[q]=2;}
    a=trial(m,x,y,3,bs)+trial(m,x+1,y,3,bs)+pc(1,1,3);if(a<best){best=a;ch16[q]=3;}
    a=trial(m,x,y,4,bs)+pc(1,1,1);if(a<best){best=a;ch16[q]=1;}}
   if(ch16[q]==0)for(int z=0;z<4;z++){int xx=x+(z&1),yy=y+(z>>1);if(xx<cw&&yy<ch)trial(m,xx,yy,ch8[q][z],bs);}
   else if(ch16[q]==1)trial(m,x,y,4,bs);else if(ch16[q]==2){trial(m,x,y,2,bs);trial(m,x,y+1,2,bs);}else{trial(m,x,y,3,bs);trial(m,x+1,y,3,bs);}
   J4+=best+lam*2;}
  J4+=pc(0,1,0);int whole=0;
  if(fits(m,sx,sy,4,4)){setcell(m,sx,sy,4,K[4],A[4][0],A[4][1]);double a=trial(m,sx,sy,5,bs)+pc(0,1,1);if(a<J4)whole=1;else for(int q=0;q<4;q++)setcell(m,sx+(q&1)*2,sy+(q>>1)*2,2,K[q],A[q][0],A[q][1]);}
  // emission
#define PART(l,s) sym(m,XPART+(l)*3+((sx||sy)?1:0),s)
#define HEAD(qq) {int kv=m->aq[(qq)]-pk;pk+=kv;int z=kv<=0?-2*kv:2*kv-1;sym(m,XAQ,MIN(z,15));for(int j=0;j<2;j++){int dv=m->alpha[j][qq]-pa[j];pa[j]+=dv;int nn,xx,tk=tok(abs(dv),&nn,&xx);sym(m,XCFL+j,tk);if(dv){raw(m,xx,nn);raw(m,dv<0,1);}}}
  if(fits(m,sx,sy,4,4))PART(0,whole);
  if(whole){HEAD(sy*cw+sx);trial_(m,sx,sy,5,bs,1);emitblk(m,bs);}
  else for(int q=0;q<4;q++){int x=sx+(q&1)*2,y=sy+(q>>1)*2;if(x>=cw||y>=ch)continue;
   if(fits(m,x,y,2,2))PART(1,ch16[q]);HEAD(y*cw+x);
#define GO(X,Y,T) {trial_(m,X,Y,T,bs,1);emitblk(m,bs);}
   if(ch16[q]==1)GO(x,y,4) else if(ch16[q]==2){GO(x,y,2);GO(x,y+1,2);} else if(ch16[q]==3){GO(x,y,3);GO(x+1,y,3);}
   else for(int z=0;z<4;z++){int xx=x+(z&1),yy=y+(z>>1);if(xx<cw&&yy<ch){PART(2,ch8[q][z]?0:1);GO(xx,yy,ch8[q][z]);}}
  }
 }
 free(act);
}
static __thread int keep_,root_; // root: light, coded by its square root so that the dark keeps its colour
static Im*mk(const u8*px,int w,int h,int ch,float q){Im*m=calloc(1,sizeof*m);m->w=w;m->h=h;m->pw=(w+7)&~7;m->ph=(h+7)&~7;m->cw=m->pw/8;m->ch=m->ph/8;m->qi=(int)q;m->q=exp2f((m->qi-16)/8.f);int n=m->pw*m->ph,c=m->cw*m->ch;
 for(int p=0;p<3;p++){m->src[p]=malloc(n*4);m->rec[p]=calloc(n,4);m->mean[p]=calloc(c,4);m->dens[p]=calloc(c,1);m->smean[p]=calloc(c,4);}
 m->aq=calloc(c,1);m->type=calloc(c,1);m->alpha[0]=calloc(c,1);m->alpha[1]=calloc(c,1);
 if(px)for(int y=0;y<m->ph;y++)for(int x=0;x<m->pw;x++){const u8*s=px+(size_t)(MIN(y,h-1)*w+MIN(x,w-1))*ch;float r=s[0],g=s[1],b=s[2];if(root_){r=sqrtf(r*255);g=sqrtf(g*255);b=sqrtf(b*255);}float Y=.299f*r+.587f*g+.114f*b;int o=y*m->pw+x;m->src[0][o]=Y;m->src[1][o]=(b-Y)*.564334f;m->src[2][o]=(r-Y)*.713267f;}
 if(px&&ch==4&&!keep_){int n0=m->pw*m->ph;u8*ok=malloc(n0);int any=0,all=1;for(int y=0;y<m->ph;y++)for(int x=0;x<m->pw;x++){int v=px[(size_t)(MIN(y,h-1)*w+MIN(x,w-1))*4+3]>0;ok[y*m->pw+x]=v;any|=v;all&=v;}
  if(any&&!all)for(int st=MAX(m->pw,m->ph),z=1;z<st;z*=2){int o[4]={-z,z,-z*m->pw,z*m->pw};u8*nk2=malloc(n0);memcpy(nk2,ok,n0);for(int y=0;y<m->ph;y++)for(int x=0;x<m->pw;x++){int i=y*m->pw+x;if(ok[i])continue;int c=0;float a[3]={0};for(int d=0;d<4;d++){int X=x+(d==0?-z:d==1?z:0),Y=y+(d==2?-z:d==3?z:0);if(X<0||Y<0||X>=m->pw||Y>=m->ph||!ok[i+o[d]])continue;c++;for(int p=0;p<3;p++)a[p]+=m->src[p][i+o[d]];}if(c){for(int p=0;p<3;p++)m->src[p][i]=a[p]/c;nk2[i]=1;}}memcpy(ok,nk2,n0);free(nk2);}
  if(any&&!all){float mu[3]={0};int c=0;for(int i=0;i<n0;i++)if(ok[i]){c++;for(int p=0;p<3;p++)mu[p]+=m->src[p][i];}for(int i=0;i<n0;i++)if(!ok[i])for(int p=0;p<3;p++)m->src[p][i]=mu[p]/c;}
  if(!any)for(int p=0;p<3;p++)memset(m->src[p],0,n0*4);free(ok);}
 return m;}
static void fr(Im*m){for(int p=0;p<3;p++){free(m->src[p]);free(m->rec[p]);free(m->mean[p]);free(m->dens[p]);free(m->smean[p]);}free(m->aq);free(m->type);free(m->alpha[0]);free(m->alpha[1]);free(m->sy);free(m->rb);free(m);}
// tables
static void initcost(){for(int k=0;k<KS;k++){cost=costk[k];for(int c=0;c<NCTX;c++){int m=c<NCOEF?c%NM:c<XEOB?0:4;for(int s=0;s<16;s++)cost[c][s]=c<XEOB?MIN(12.f,.4f+fabsf(s-m*.45f)*(1.8f/(1+m*.35f))+(c>=NCOEF&&!s?9:0)):c<XEM?3.f:c<XDC?2.f:c<XPART?1+s*.6f:c<XAQ?1.6f:.6f+s*1.f;}}}
static u8 tb[KS][NCTX][16];
static u32 wt(int v){return v<16?v:(u32)(16+(v&15))<<((v>>4)-1);}
static void norm(const u8*v,u16*f){u32 W[16];u64 t=0;int b=0;for(int s=0;s<16;s++){W[s]=wt(v[s]);t+=W[s];if(W[s]>W[b])b=s;}int left=4096;for(int s=0;s<16;s++){f[s]=MAX(1,(u32)((u64)W[s]*4096/t));left-=f[s];}f[b]+=left;}
static void quant(){for(int k=0;k<nk;k++)for(int c=0;c<NCTX;c++){u64 t=0;u32 mx=1;for(int s=0;s<16;s++){t+=cntk[k][c][s];mx=MAX(mx,cntk[k][c][s]);}
  for(int s=0;s<16;s++){double x=t?cntk[k][c][s]*65535./mx:(s?0:1);if(x&&x<1)x=1;int v=0;while(v<255&&wt(v+1)<=x)v++;if(v<255&&wt(v+1)-x<x-wt(v))v++;tb[k][c][s]=v;}
  norm(tb[k][c],fqk[k][c]);for(int s=0;s<16;s++)costk[k][c][s]=12-log2f(fqk[k][c][s]);}}
// alpha plane, exact. Two-valued neighbourhoods use their pattern as context.
static void alpha(Im*m,const u8*px){int w=m->w,h=m->h,cw=(w+7)/8;u8*st=calloc(1,cw+1),left;
#define AP(X,Y) px[((Y)*w+(X))*4+3]
 // Cells of 8x8 are clear, solid or mixed. Only mixed ones code their pixels.
 for(int cy=0;cy<h;cy+=8){left=0;for(int cx=0;cx<w;cx+=8){int xe=MIN(cx+8,w),ye=MIN(cy+8,h),f=AP(cx,cy),k=f==0?0:f==255?1:2;for(int y=cy;y<ye&&k<2;y++)for(int x=cx;x<xe;x++)if(AP(x,y)!=f){k=2;break;}
  sym(m,XCELL+left*3+st[cx/8],k);left=st[cx/8]=k;if(k<2)continue;
  for(int y=cy;y<ye;y++)for(int x=cx;x<xe;x++){
  int W=x?AP(x-1,y):y?AP(x,y-1):255,N=y?AP(x,y-1):W,C=x&&y?AP(x-1,y-1):N,E=y&&x<w-1&&(y==cy||x<cx+7)?AP(x+1,y-1):N,WW=x>1?AP(x-2,y):W,NN=y>1?AP(x,y-2):N;
  int lo=MIN(W,N),hi=MAX(W,N),p=C>=hi?lo:C<=lo?hi:W+N-C,c;
  #define BI(v) ((v)==0||(v)==255)
  if(BI(W)&&BI(N)&&BI(C)&&BI(E)&&BI(WW)&&BI(NN))c=(W&1)|(N&2)|(C&4)|(E&8)|(WW&16)|(NN&32);else c=64+MIN(15,bl(abs(W-C)+abs(N-C)+abs(E-N)));
  int d=(signed char)(AP(x,y)-p),v=d==-128?255:d<=0?-2*d:2*d-1;
  int t,n=0,r=0;if(v<6)t=v;else if(v<8)t=6,n=1,r=v&1;else if(v<128){int b=bl(v);t=7+(b-4)*2+((v>>(b-2))&1);n=b-2;r=v&((1<<n)-1);}else{t=15;n=7;r=v-128;}
  sym(m,XLP+c,t);raw(m,r,n);}}}
 free(st);}
// output: header, four rANS states that take turns, forward words, backward bits
static u8*finish(Im*m,int ch,int*len){u32 bits=0;for(int i=0;i<m->nr;i++)bits+=m->rb[i]&31;u8*o=calloc(1,80+m->ns*2+bits/8+16);int n=0;
 int lw=bl(m->w)-1,lh=bl(m->h)-1,p2=(1<<lw)==m->w&&(1<<lh)==m->h;o[n++]=(ch==4)|(p2?2:0);if(p2)o[n++]=lw|lh<<4;else{o[n++]=m->w;o[n++]=m->w>>8;o[n++]=m->h;o[n++]=m->h>>8;}
 o[n++]=m->qi;for(int b=0;b<8;b+=2)o[n++]=m->grain[b]|m->grain[b+1]<<4;
 u16*w=malloc((m->ns+8)*2);int nw=0;u32 x[4]={65536,65536,65536,65536};static __thread u16 cm[NCTX][17];static __thread int have=0;
 if(have!=tabgen){have=tabgen;for(int c=0;c<NCTX;c++){cm[c][0]=0;for(int s=0;s<16;s++)cm[c][s+1]=cm[c][s]+fqk[0][c][s];}}
 for(int i=m->ns-1;i>=0;i--){int c=m->sy[i]>>4,s=m->sy[i]&15;u32 f=fqk[0][c][s],*X=x+(i&3);if(*X>=(u64)f<<20){w[nw++]=*X;*X>>=16;}*X=(*X/f<<12)+*X%f+cm[c][s];}
 for(int j=0;j<4;j++){for(int b=0;b<4;b++)o[n++]=x[j]>>(8*b);}
 while(nw--){o[n++]=w[nw];o[n++]=w[nw]>>8;}free(w);
 int nb=(bits+7)/8;u32 at=0;for(int i=0;i<m->nr;i++){int k=m->rb[i]&31;u32 v=m->rb[i]>>5;for(int j=k-1;j>=0;j--,at++)if(v>>j&1)o[n+nb-1-(at>>3)]|=128>>(at&7);}
 *len=n+nb;return o;}
// driver
static u8*finish(Im*m,int ch,int*len);
typedef struct{char id[72];int w,h,ch;size_t at;float q;double bits;double sec;int set,dust;u8*out;int len;}It;
static It*it;static int ni,next_,split_;static u8*data;static int pass_;static const char*outdir;
static void*work(void*z){for(;;){int i=__sync_fetch_and_add(&next_,1);if(i>=ni)return 0;It*e=it+i;cost=costk[e->set];keep_=e->dust>>1&1;root_=e->dust>>2&1;Im*m=mk(data+e->at,e->w,e->h,e->ch,e->q);encode(m,0);int n0=m->ns,r0=m->nr;double b0=m->rbits,exact=0;if(e->ch==4){alpha(m,data+e->at);exact=m->rbits-b0;for(int j=n0;j<m->ns;j++)exact+=cost[m->sy[j]>>4][m->sy[j]&15];}int soft=0;Im*am=0;if(e->ch==4){const u8*z=data+e->at;int n=e->w*e->h,s=0;for(int k=0;k<n;k++)s+=z[k*4+3]>8&&z[k*4+3]<247;if(s*8>n)soft=1;}
  if(soft){u8*g=malloc((size_t)e->w*e->h*3);const u8*z=data+e->at;for(int k=0;k<e->w*e->h;k++)g[k*3]=g[k*3+1]=g[k*3+2]=z[k*4+3];am=mk(g,e->w,e->h,3,MIN(32,e->q-4));free(g);encode(am,0);double sb=am->rbits+168;for(int j=0;j<am->ns;j++)sb+=cost[am->sy[j]>>4][am->sy[j]&15];if(sb<exact){m->ns=n0;m->nr=r0;m->rbits=b0;}else{fr(am);am=0;}}for(int b=0;b<8;b++)m->grain[b]=!(e->dust&1)?0:MIN(15,lrint(32*P[NOISE]*sqrt(m->gs[b]/(m->gn[b]+1))));if(pass_){if(am){int la,lc;u8*oa=finish(am,3,&la),*oc=finish(m,3,&lc);e->len=la+lc+4;e->out=malloc(e->len);/* colour, alpha, alpha length */oc[0]|=4;memcpy(e->out,oc,lc);memcpy(e->out+lc,oa,la);for(int b=0;b<4;b++)e->out[lc+la+b]=la>>(8*b);free(oa);free(oc);}else e->out=finish(m,e->ch,&e->len);if(keep_)e->out[0]|=8;if(root_)e->out[0]|=32;if(outdir&&P[NOISE]>0){m->ns=m->nr=0;m->rbits=0;encode(m,0);}}
  double bb=1e30;int bs=0;for(int k=0;k<nk;k++){double b=m->rbits+32+40;for(int j=0;j<m->ns;j++)b+=costk[k][m->sy[j]>>4][m->sy[j]&15];if(am){b+=am->rbits+104;for(int j=0;j<am->ns;j++)b+=costk[k][am->sy[j]>>4][am->sy[j]&15];}if(b<bb)bb=b,bs=k;}e->bits=bb;if(split_==3)bs=e->set;e->set=bs;
  pthread_mutex_lock(&mu);for(int j=0;j<m->ns;j++)cntk[bs][m->sy[j]>>4][m->sy[j]&15]++;if(am)for(int j=0;j<am->ns;j++)cntk[bs][am->sy[j]>>4][am->sy[j]&15]++;pthread_mutex_unlock(&mu);
  if(pass_&&outdir){char f[512];snprintf(f,512,"%s/%s.ppm",outdir,e->id);FILE*o=fopen(f,"wb");fprintf(o,"P6\n%d %d\n255\n",e->w,e->h);u8*r=malloc(e->w*3);for(int y=0;y<e->h;y++){for(int x=0;x<e->w;x++){int k=y*m->pw+x;float Y=m->rec[0][k],B=m->rec[1][k],R=m->rec[2][k];float v[3]={Y+1.402f*R,Y-.344136f*B-.714136f*R,Y+1.772f*B};for(int c=0;c<3;c++){float z=v[c]<0?0:v[c]>255?255:v[c];if(root_)z=z*z/255;r[x*3+c]=(u8)(z+.5f);}}fwrite(r,3,e->w,o);}fclose(o);free(r);}
  if(am)fr(am);fr(m);}}
static void run(int th){pthread_t t[64];next_=0;for(int i=0;i<th;i++)pthread_create(t+i,0,work,0);for(int i=0;i<th;i++)pthread_join(t[i],0);}
#ifndef NOMAIN
int main(int c,char**v){ // corpus.idx corpus.raw q outdir threads passes [k=v...]
 double D[]={.08,1,3.5,1,1,.6,.7,3.5,0,.6,0,.7,1.3,0,0,0};memcpy(P,D,sizeof D);float q=atof(v[3]);outdir=v[4][0]=='-'?0:v[4];int th=atoi(v[5]),np=atoi(v[6]);
 for(int i=7;i<c;i++){int k;double x;if(sscanf(v[i],"%d=%lf",&k,&x)==2)P[k]=x;}
 if(getenv("VAR"))VAR=atoi(getenv("VAR"));init();steps();isteps();initcost();{u32 r=2654435761u;for(int i=0;i<2048;i++){r^=r<<13;r^=r>>17;r^=r<<5;coin[i]=r&65536?.03125f:-.03125f;}}FILE*f=fopen(v[1],"r");it=calloc(16384,sizeof*it);while(fscanf(f,"%71s %d %d %d %zu %f %d",it[ni].id,&it[ni].w,&it[ni].h,&it[ni].ch,&it[ni].at,&it[ni].q,&it[ni].dust)==7){if(q>=0)it[ni].q=q;ni++;}fclose(f);
 f=fopen(v[2],"rb");fseek(f,0,2);size_t n=ftell(f);rewind(f);data=malloc(n);if(fread(data,1,n,f)!=n)return 1;fclose(f);
 for(int p=0;p<np;p++){pass_=p==np-1;memset(cntk,0,sizeof cntk);if(p==1&&getenv("K")){nk=atoi(getenv("K"));/* seed by bits per pixel */ double v[8192];for(int i=0;i<ni;i++)v[i]=it[i].bits/it[i].w/it[i].h;for(int i=0;i<ni;i++){int r=0;for(int j=0;j<ni;j++)r+=v[j]<v[i];it[i].set=r*nk/ni;}for(int k=1;k<nk;k++)memcpy(costk[k],costk[0],sizeof costk[0]);split_=3;}else split_=0;double t=now();run(th);double b=0,px=0;for(int i=0;i<ni;i++)b+=it[i].bits,px+=(double)it[i].w*it[i].h;fprintf(stderr,"pass %d %.0f bytes %.4f bpp %.1fs\n",p,b/8,b/px,now()-t);if(p<np-1){quant();tabgen++;}}
 if(getenv("BRK")){const char*nm[]={"coef","last","eob","em","dc","part","aq","cfl"};int lim[]={0,XLAST,XEOB,XEM,XDC,XPART,XAQ,XCFL,NCTX};double tot=0;for(int g=0;g<8;g++){double b[2]={0};u64 n=0,z=0;for(int k=lim[g];k<lim[g+1];k++)for(int s=0;s<16;s++){int half=g<2?(k-lim[g])*2/(lim[g+1]-lim[g]):0;b[half]+=cntk[0][k][s]*costk[0][k][s];n+=cntk[0][k][s];if(!s)z+=cntk[0][k][s];}tot+=b[0]+b[1];fprintf(stderr,"%s %.0f + %.0f bytes, %llu syms %.2f zero\n",nm[g],b[0]/8,b[1]/8,(unsigned long long)n,(double)z/n);}double all=0;for(int i=0;i<ni;i++)all+=it[i].bits;fprintf(stderr,"raw+hdr %.0f\n",(all-tot)/8);}
 if(getenv("OUT")){FILE*o=fopen(getenv("OUT"),"wb");u32 n=0;fwrite("UTX1",1,4,o);for(int p=0;p<3;p++){fwrite(DS[p],2,NT,o);fwrite(SX[p],2,NT,o);fwrite(SY[p],2,NT,o);}fwrite(GR,2,3,o);fwrite(tb[0],1,sizeof tb[0],o);n=ftell(o);for(int i=0;i<ni;i++){fwrite(it[i].out,1,it[i].len,o);it[i].at=n;n+=it[i].len;}fclose(o);for(int i=0;i<ni;i++)printf("%s %d %d %d %zu\n",it[i].id,it[i].w,it[i].h,it[i].len,it[i].at);return 0;}
 for(int i=0;i<ni;i++)printf("%s %d %d %.0f\n",it[i].id,it[i].w,it[i].h,it[i].bits/8);
}
#endif

// UTM1 map meshes. Rows of xyz, uv, lightmap uv and material become corner references plus predicted attributes.
// The same walk encodes and decodes: x() codes a bit in either direction.
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <stdio.h>
typedef uint8_t u8;typedef uint16_t u16;typedef uint32_t u32;typedef uint64_t u64;typedef int32_t i32;typedef int64_t i64;
typedef struct{u32 range;u64 low;u8 cache;u64 pend;int dec;u32 code;u8*b;size_t n,cap,at;}Rc;
typedef struct{u16 a,b,n;}P2;
static void outb(Rc*r,u8 v){if(r->n==r->cap)r->b=realloc(r->b,r->cap=r->cap*2+4096);r->b[r->n++]=v;}
static void shiftlow(Rc*r){if(!r->pend){/* the first byte, even 0xff, has nothing before it to carry into */r->cache=r->low>>24;r->pend=1;r->low=(u32)r->low<<8;return;}if((u32)r->low<0xff000000u||(r->low>>32)){u8 c=r->low>>32;if(r->pend){outb(r,r->cache+c);while(--r->pend)outb(r,0xff+c);}r->cache=r->low>>24;r->pend=0;r->pend++;}else r->pend++;r->low=(u32)r->low<<8;}
// How fast the two estimates follow. Shapes change character quickly, plain files do not.
#ifndef RF
#define RF 3
#define RS 6
#endif
static double BITS[16];static int KIND;
// Trained starting odds, one byte a context (0 = unknown). While training, counts of zeros and ones by context.
static u8*PRIOR;static u32*TALLY;static P2*TBASE;
static void odds(P2*m,size_t n,const u8*prior){for(size_t i=0;i<n;i++)m[i].n=0,m[i].a=m[i].b=prior&&prior[i]?prior[i]*128:16384;}
static int x(Rc*r,P2*p,int bit){// q = probability of zero
#ifdef STEADY
 u32 q=(p->a+p->b)>>5;if(q<8)q=8;if(q>2040)q=2040;u32 m=(r->range>>11)*q;q*=2;
#else
 u32 q=(p->a+p->b)>>4;if(q<4)q=4;if(q>4092)q=4092;u32 m=(r->range>>12)*q;
#endif

 if(r->dec){bit=r->code>=m;if(bit){r->code-=m;r->range-=m;}else r->range=m;while(r->range<(1u<<24)){r->range<<=8;r->code=r->code<<8|(r->at<r->n?r->b[r->at]:0);r->at++;}}
 else{if(TALLY)TALLY[(p-TBASE)*2+bit]++;BITS[KIND]-=log2((bit?4096-q:q)/4096.);if(bit){r->low+=m;r->range-=m;}else r->range=m;while(r->range<(1u<<24)){r->range<<=8;shiftlow(r);}}
 int f=RF,g=RS;
#ifndef STEADY
 // A new context learns from its first bits at once, and settles down after.
 f=p->n<RF?p->n+1:RF;g=p->n<RS?p->n+1:RS;if(p->n<RS)p->n++;
#endif
 if(bit){p->a-=p->a>>f;p->b-=p->b>>g;}else{p->a+=(32768-p->a)>>f;p->b+=(32768-p->b)>>g;}
 return bit;}
typedef struct{P2 zero[4],sign[2],len[32],tz[32][16],mid[32][32];}Num;
// signed integer: length, trailing zeros, then the bits between
static int num(Rc*r,Num*m,int z,i32 v){u32 a=v<0?-v:v;if(!x(r,&m->zero[z],a!=0))return 0;int s=x(r,&m->sign[0],v<0);
 int L=a?32-__builtin_clz(a):0,i=1;while(i<31&&x(r,&m->len[i],L>i))i++;L=i;int tz=a?__builtin_ctz(a):0,t=0;while(t<L-1&&x(r,&m->tz[L][t>15?15:t],tz>t))t++;
 u32 o=0;for(int b=L-1;b>=t;b--){int one=b==L-1||b==t;int bit;if(one)bit=1;else bit=x(r,&m->mid[L][L-1-b>2?3+b:(L-1-b)],a>>b&1);o|=(u32)bit<<b;}
 return s?-(i32)o:(i32)o;}
// 1/64 units: snap to 1/8 when that is within 1/64, otherwise to 1/32
static i32 grid(float v){double q=v*64.;i32 e=(i32)(8*rint(q/8));if(fabs(q-e)<=1.0)return e;return (i32)(2*rint(q/2));}
typedef struct{int ax;double au,bu,cu,av,bv,cv;}Map; // u = au*p[i]+bu*p[j]+cu
static const int AI[3]={1,0,0},AJ[3]={2,2,1};
typedef struct{i32 p[3];double u[2],l[2];int m,lm;}G; // geometry vertex, last light uv
#define UQ 4096.
#define LQ 32768.
#define NMAP 4
typedef struct{P2 tri[6][64][512];P2 far[32],farb[32][32],mat[2],lmsame[8],hit[2][8][NMAP*2+4],phit[4][8][8],lflag;P2 again[4][4];Num pos[3][2],uv[2][2],lt[2][2],mt;}Model;
static int fit(const G*a,const G*b,const G*c,int k,Map*m){ // k: 0 texture, 1 light
 double e1[3],e2[3];for(int i=0;i<3;i++){e1[i]=(b->p[i]-a->p[i])/64.;e2[i]=(c->p[i]-a->p[i])/64.;}
 double n[3]={e1[1]*e2[2]-e1[2]*e2[1],e1[2]*e2[0]-e1[0]*e2[2],e1[0]*e2[1]-e1[1]*e2[0]};int ax=fabs(n[2])>=fabs(n[0])&&fabs(n[2])>=fabs(n[1])?2:fabs(n[1])>=fabs(n[0])?1:0;
 if(fabs(n[ax])<1)return 0;int i=AI[ax],j=AJ[ax];double d=e1[i]*e2[j]-e1[j]*e2[i];
 const double*ua=k?a->l:a->u,*ub=k?b->l:b->u,*uc=k?c->l:c->u;double r[2][3];
 for(int q=0;q<2;q++){double s=ub[q]-ua[q],t=uc[q]-ua[q];double A=(s*e2[j]-t*e1[j])/d,Bb=(t*e1[i]-s*e2[i])/d;r[q][0]=A;r[q][1]=Bb;r[q][2]=ua[q]-A*(a->p[i]/64.)-Bb*(a->p[j]/64.);}
 m->ax=ax;m->au=r[0][0];m->bu=r[0][1];m->cu=r[0][2];m->av=r[1][0];m->bv=r[1][1];m->cv=r[1][2];return 1;}
static void apply(const Map*m,const i32*p,const i32*o,const double*b,double*u){ // o: anchor vertex or null
 double s=p[AI[m->ax]]/64.,t=p[AJ[m->ax]]/64.;
 if(o){double c=o[AI[m->ax]]/64.,d=o[AJ[m->ax]]/64.;u[0]=b[0]+m->au*(s-c)+m->bu*(t-d);u[1]=b[1]+m->av*(s-c)+m->bv*(t-d);}
 else{u[0]=m->au*s+m->bu*t+m->cu;u[1]=m->av*s+m->bv*t+m->cv;}}
static void push(Map*c,const Map*m){int k=0;for(;k<NMAP-1;k++)if(c[k].ax==m->ax&&fabs(c[k].au-m->au)+fabs(c[k].bu-m->bu)+fabs(c[k].av-m->av)+fabs(c[k].bv-m->bv)<1e-4)break;for(;k>0;k--)c[k]=c[k-1];c[0]=*m;}
// attributes in units of 1/q. Candidate maps first, then a delta from the previous corner.
static void attr(Rc*r,Model*M,int k,double q,double tol,Map*c,const G*anchor,const G*back,const G*back2,const i32*p,const double*want,double*got,Num*nm,int*last){
 P2*h=M->hit[k][*last];int n=0;double t[2];
 for(int j=0;j<NMAP*2+1;j++){
  if(j==NMAP*2){if(!back||!back2)break;const double*b=k?back->l:back->u,*d=k?back2->l:back2->u;t[0]=2*b[0]-d[0];t[1]=2*b[1]-d[1];}
  else{const Map*m=&c[j>>1];if(m->ax<0)continue;if((j&1)^k){ /* texture tries absolute first, light tries anchored first */ if(!anchor&&(1))continue;}
   int anch=k?!(j&1):(j&1);if(anch&&!anchor)continue;apply(m,p,anch?anchor->p:0,anch?(k?anchor->l:anchor->u):0,t);}
  int ok=!r->dec&&fabs(t[0]-want[0])*q<=tol&&fabs(t[1]-want[1])*q<=tol;
  if(x(r,&h[j],!ok)==0){got[0]=t[0];got[1]=t[1];*last=j<6?j:6;return;}n++;}
 *last=7;const double*b=anchor?(k?anchor->l:anchor->u):got;double z[2]={0,0};if(!anchor)b=z;
 for(int i=0;i<2;i++){double e=floor(b[i]*q+.5);i32 v=r->dec?0:(i32)(floor(want[i]*q+.5)-e);v=num(r,&nm[i],anchor?0:1,v);got[i]=(e+v)/q;}
}
// rows: n*8 words
static void walk(Rc*r,float*rows,int n){
 Model*M=malloc(sizeof*M);odds((P2*)M,sizeof*M/sizeof(P2),PRIOR);TBASE=(P2*)M;
 G*g=malloc(sizeof(G)*(n+1));int ng=0;int*hash=0;u32 hm=0;int*nx=0;
 if(!r->dec){hm=1;while(hm<(u32)n*2)hm*=2;hash=malloc(4*hm);memset(hash,-1,4*hm);hm--;nx=malloc(4*(n+1));}
 u32 pm=1;while(pm<(u32)n)pm*=2;int*seen=malloc(4*pm),*old=malloc(4*(n+1));memset(seen,-1,4*pm);pm--;int ag=0;
 int t0[3]={-1,-1,-1},t1[3]={-1,-1,-1};G c0[3],c1[3];memset(c0,0,sizeof c0);memset(c1,0,sizeof c1);int have=0;int mat=0;
 Map cu[NMAP],cl[NMAP];for(int i=0;i<NMAP;i++)cu[i].ax=cl[i].ax=-1;int lu=7,ll=7,pat=0,last=-1;int ph[3]={0,0,0};
 for(int f=0;f<n;f+=3){int t[3]={-1,-1,-1};G c[3];int np=0;
  for(int k=0;k<3&&f+k<n;k++){float*w=rows+(size_t)(f+k)*8;i32 p[3]={0};double u[2]={0},l[2]={0};int id=-1,wm=0;
   if(!r->dec){for(int i=0;i<3;i++)p[i]=grid(w[i]);u[0]=w[3];u[1]=w[4];l[0]=w[5];l[1]=w[6];wm=((u32*)w)[7];
    u32 key[6];memcpy(key,w,20);key[5]=wm;u32 H=0;for(int i=0;i<6;i++)H=(H^key[i])*0x9e3779b1u,H^=H>>15;H&=hm;
    for(id=hash[H];id>=0;id=nx[id])if(g[id].m==wm&&!memcmp(rows+(size_t)g[id].lm*8,w,20))break;
    if(id<0){nx[ng]=hash[H];hash[H]=ng;}}
   // reference: new, previous triangle's corners, the one before's, far
   int cand[6]={t0[0],t0[1],t0[2],t1[0],t1[1],t1[2]};int s=id<0?0:7;if(id>=0)for(int j=0;j<6;j++)if(cand[j]==id){s=j+1;break;}
   KIND=0;P2*tp=M->tri[k*2+(have>0)][pat&63];int node=1;for(int b=2;b>=0;b--)node=node*2+x(r,&tp[(np&63)*8+node],s>>b&1);s=node-8;np=np*8+s;
   if(s>0&&s<7)id=cand[s-1];
   if(s==7){int d=ng-1-id,L=d?32-__builtin_clz(d):0,i=0;while(i<31&&x(r,&M->far[i],L>i))i++;d=r->dec?(i?1<<(i-1):0):d;for(int b=i-2;b>=0;b--){int v=x(r,&M->farb[i][b],d>>b&1);if(r->dec)d|=v<<b;}id=ng-1-d;if(id<0||id>=ng){id=0;}}
   int fresh=s==0;G v;const G*anchor=k?&c[k-1]:0;
   if(fresh){memset(&v,0,sizeof v);KIND=1;
    int mz=x(r,&M->mat[ng==0],wm!=mat);if(mz)mat+=num(r,&M->mt,0,wm-mat);v.m=mat;
    // position candidates: parallelogram, corners, last vertex
    KIND=2;const G*A=k?&c[k-1]:(ng?&g[ng-1]:0),*Bq=k==2?&c[0]:0;i32 par[3];int hp=0;
    if(k==2){int o=-1;/* previous triangle corner not shared with c0,c1 */ if(have){for(int j=0;j<3;j++)if(t0[j]!=t[0]&&t0[j]!=t[1])o=j;int sh=0;for(int j=0;j<3;j++)sh+=t0[j]==t[0]||t0[j]==t[1];if(sh!=2)o=-1;}
     if(o>=0){hp=1;for(int i=0;i<3;i++)par[i]=c[0].p[i]+c[1].p[i]-c0[o].p[i];}}
    int whole=0;if(A){int ia=k?t[k-1]:ng-1,e=old[ia];int prev=-1;for(int tries=0,sl=0;tries<3&&e>=0&&!whole;tries++,e=old[e])for(int d=0;d<2&&!whole;d++){int z=d?e+1:e-1;if(z<0||z>=ng)continue;const i32*q=g[z].p;if(q[0]==A->p[0]&&q[1]==A->p[1]&&q[2]==A->p[2])continue;if(prev>=0&&!memcmp(q,g[prev].p,12))continue;prev=z;
      if(x(r,&M->again[ag][sl],!(q[0]==p[0]&&q[1]==p[1]&&q[2]==p[2]))==0){memcpy(v.p,q,12);whole=1;}if(++sl>3)sl=3;}
     ag=(ag<<1|whole)&3;}
    if(!whole)for(int i=0;i<3;i++){int cx=(k==0?3:k==1?2:hp?0:1);P2*h=M->phit[cx][(i?ph[0]:3)*1+(i>1&&ph[1]?4:0)];int done=0,wh=3;
     if(hp&&x(r,&h[0],p[i]!=par[i])==0){v.p[i]=par[i];done=1;wh=0;}
     if(!done&&A&&x(r,&h[1+4*(i==2)],p[i]!=A->p[i])==0){v.p[i]=A->p[i];done=1;wh=1;}
     if(!done&&Bq&&Bq->p[i]!=A->p[i]&&x(r,&h[2+4*(i==2)],p[i]!=Bq->p[i])==0){v.p[i]=Bq->p[i];done=1;wh=2;}
     if(!done){i32 b=A?A->p[i]:0;v.p[i]=b+num(r,&M->pos[i][k==0],0,p[i]-b);}
     if(i<2)ph[i]=wh>2?3:wh;}
    KIND=3;
    // the map of a neighbouring triangle in this face is already newest
    attr(r,M,0,UQ,1.01,cu,anchor,0,0,v.p,u,v.u,M->uv[0],&lu);
    if(!r->dec)v.lm=f+k;id=ng;{u32 H=((u32)v.p[0]*0x9e3779b1u)^((u32)v.p[1]*0x85ebca6bu)^((u32)v.p[2]*0xc2b2ae35u);H^=H>>15;H&=pm;/* chain to the latest vertex at this spot */int e=seen[H];while(0);old[ng]=(e>=0&&!memcmp(g[e].p,v.p,12))?e:-1;seen[H]=ng;}}
   else{v=g[id];}
   KIND=4;int same=0;if(!fresh)same=!x(r,&M->lmsame[(s==7)+2*(k)],!(fabs(v.l[0]-l[0])*LQ<=1.01&&fabs(v.l[1]-l[1])*LQ<=1.01));
   if(!same){double got[2];attr(r,M,1,LQ,1.01,cl,anchor,have>0?&c0[k]:0,have>1?&c1[k]:0,v.p,l,got,M->lt[0],&ll);v.l[0]=got[0];v.l[1]=got[1];}
   if(fresh)g[ng++]=v;else{int keep=g[id].lm;g[id].l[0]=v.l[0];g[id].l[1]=v.l[1];g[id].lm=keep;}
   c[k]=v;t[k]=id;
   if(r->dec){w[0]=v.p[0]/64.;w[1]=v.p[1]/64.;w[2]=v.p[2]/64.;w[3]=v.u[0];w[4]=v.u[1];w[5]=v.l[0];w[6]=v.l[1];((u32*)w)[7]=v.m;}
  }
  Map m;if(fit(&c[0],&c[1],&c[2],0,&m))push(cu,&m);if(fit(&c[0],&c[1],&c[2],1,&m))push(cl,&m);
  memcpy(c1,c0,sizeof c0);memcpy(c0,c,sizeof c);memcpy(t1,t0,12);memcpy(t0,t,12);have++;pat=(np>>3&7)|(np&7)<<3;last=np;}
 free(M);free(g);free(seen);free(old);free(hash);free(nx);}
static u8*enc(float*rows,int n,size_t*len){Rc r={.range=~0u};walk(&r,rows,n);for(int i=0;i<5;i++)shiftlow(&r);*len=r.n;return r.b;}
static void dec(const u8*b,size_t len,float*rows,int n){Rc r={.range=~0u,.dec=1,.b=(u8*)b,.n=len};r.at=0;for(int i=0;i<4;i++)r.code=r.code<<8|b[r.at++];walk(&r,rows,n);}

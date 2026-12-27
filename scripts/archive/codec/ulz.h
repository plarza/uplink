// ULZ1: one long history, adaptive binary coding. Needs utm.h for Rc, P2 and x().
#define LZS 7 // 0 to 3 literals since a copy, 4 copy, 5 repeat distance, 6 one byte at the last distance
typedef struct{P2 ism[LZS][4],rep[LZS],r0[LZS],r1[LZS],r2[LZS],one[LZS][4],lit[3][1024][0x300],lc[2][2],llow[2][4][8],lmid[2][4][8],lhigh[2][256],slot[4][64],mid[64][32],al[16];}LM;
static int lt(Rc*r,P2*p,int bits,int v){int n=1;for(int b=bits-1;b>=0;b--)n=n*2+x(r,&p[n],v>>b&1);return n-(1<<bits);}
static u32 raw_(Rc*r,int bits,u32 v){u32 o=0;for(int b=bits-1;b>=0;b--){r->range>>=1;int bit;if(r->dec){bit=r->code>=r->range;if(bit)r->code-=r->range;}else{bit=v>>b&1;if(bit)r->low+=r->range;}o|=(u32)bit<<b;while(r->range<(1u<<24)){r->range<<=8;if(r->dec){r->code=r->code<<8|(r->at<r->n?r->b[r->at]:0);r->at++;}else shiftlow(r);}}return o;}
static int lzlen(Rc*r,LM*m,int k,int ps,int l){l-=2;if(!x(r,&m->lc[k][0],l>=8))return 2+lt(r,m->llow[k][ps],3,l);if(!x(r,&m->lc[k][1],l>=16))return 10+lt(r,m->lmid[k][ps],3,l-8);return 18+lt(r,m->lhigh[k],8,l-16);}
#define LMAX 273
static u32 lzdist(Rc*r,LM*m,int l,u32 d){int ls=l<5?l-2:3;int s=0;if(!r->dec){if(d<4)s=d;else{int b=31-__builtin_clz(d);s=b*2+(d>>(b-1)&1);}}s=lt(r,m->slot[ls],6,s);if(s<4)return s;int fb=(s>>1)-1;u32 base=(2|(s&1))<<fb;if(fb<=4){u32 v=0;int n=1;for(int i=0;i<fb;i++){int b=x(r,&m->mid[s][n],(d-base)>>i&1);n=n*2+b;v|=(u32)b<<i;}return base+v;}
 u32 hi=raw_(r,fb-4,(d-base)>>4);u32 v=0;int n=1;for(int i=0;i<4;i++){int b=x(r,&m->al[n],(d-base)>>i&1);n=n*2+b;v|=(u32)b<<i;}return base+(hi<<4)+v;}
static void literal(Rc*r,LM*m,int mode,u8*o,size_t i,int st,u32 rep0){int pv=i?o[i-1]:0;P2*p=m->lit[mode][((mode?i&3:0)<<8)|(mode>1?pv>>5:pv)|(0)];int s=r->dec?0:o[i];int n=1;
 if(st>=4&&i>=rep0+1){int mb=o[i-rep0-1];int off=0x100;for(int b=7;b>=0;b--){int k=mb>>b&1;int bit=x(r,&p[off?0x100+(k<<8)+n:n],s>>b&1);n=n*2+bit;if(k!=bit)off=0;}}
 else while(n<256){int b=7-(31-__builtin_clz(n));n=n*2+x(r,&p[n],s>>b&1);}
 if(r->dec)o[i]=n;}
// file starts tell the literal model apart: mode per range
typedef struct{size_t end;int mode;}Rng;
static void lz(Rc*r,u8*o,size_t n,const Rng*g){LM*m=malloc(sizeof*m);for(P2*p=(P2*)m;p<(P2*)(m+1);p++)p->a=p->b=16384;int st=0;u32 rp[4]={0,1,2,3};
 int*h=0,*c=0,*h2=0;if(!r->dec){h=malloc(4<<22);memset(h,-1,4<<22);h2=malloc(4<<16);memset(h2,-1,4<<16);c=malloc(4*(n+1));}
 #define H4(i) ((*(u32*)(o+i)*0x9E3779B1u)>>10)
 #define H3(i) (((*(u32*)(o+i)&0xffffff)*0x9E3779B1u)>>16)
 size_t i=0,ins=0;const Rng*q=g;
 int pl=0;u32 pd=0;int have=0;
 while(i<n){while(i>=q->end)q++;int ps=i&3,len=0;u32 dist=0;int which=-1;
  if(!r->dec){
   #define INS(k) while(ins<(k)){if(ins+4<n){u32 a=H4(ins);c[ins]=h[a];h[a]=ins;h2[H3(ins)]=ins;}ins++;}
   #define FIND(I,L,D,Wh) {L=0;Wh=-1;D=0;size_t mx=MIN((size_t)LMAX,n-(I));if(mx>=4){int rl=0,rw=0;for(int k=0;k<4;k++){if((I)<rp[k]+1u)continue;const u8*a=o+(I),*b=a-rp[k]-1;size_t e=0;while(e<mx&&a[e]==b[e])e++;if((int)e>rl)rl=e,rw=k;}\
     INS(I);int bl=0;u32 bd=0;if((I)+4<n){int z=h2[H3(I)];if(z>=0&&(I)-z<4096){size_t e=0;while(e<mx&&o[(I)+e]==o[z+e])e++;if(e>=3)bl=e,bd=(I)-z-1;}int t=0;for(int z=h[H4(I)];z>=0&&t<DEPTH;z=c[z],t++){if(o[z+bl]!=o[(I)+bl])continue;size_t e=0;while(e<mx&&o[(I)+e]==o[z+e])e++;u32 dd=(I)-z-1;if((int)e>bl&&((int)e>bl+1||bl==0||dd>>7<=bd||e>12)){bl=e;bd=dd;if(e==mx)break;}}}\
     if(rl>=2&&(rl+1>=bl||(rl+2>=bl&&bd>>9)||(rl+3>=bl&&bd>>15))){L=rl;Wh=rw;D=rp[rw];}else if(bl>=3&&!(bl==3&&bd>2048)&&!(bl==4&&bd>1<<19)){L=bl;D=bd;}}}
   if(have){len=pl;dist=pd;which=have-2;have=0;}else FIND(i,len,dist,which);
   if(len>=2&&len<64&&i+1<n){int l2,w2;u32 d2;FIND(i+1,l2,d2,w2);if(l2>=2&&(l2>len+1||(l2==len+1&&!(d2>>7>dist&&w2<0))||(l2>=len&&w2>=0&&which<0)||(l2+1==len&&l2>=3&&dist>>7>d2&&which<0&&w2<0))){len=0;which=-1;pl=l2;pd=d2;have=w2+2;}}
   if(len<2&&i>=rp[0]+1u&&o[i]==o[i-rp[0]-1]&&st>=0&&0)len=0;}
  int ism=x(r,&m->ism[st][ps],len>=2);
  if(!ism){literal(r,m,q->mode,o,i,st,rp[0]);st=st<4?0:st-3;i++;continue;}
  // states: 0..3 after literals, 4 match, 5 rep
  int isr=x(r,&m->rep[st],which>=0);
  if(!isr){int l=lzlen(r,m,0,ps,len);u32 d=lzdist(r,m,l,dist);rp[3]=rp[2];rp[2]=rp[1];rp[1]=rp[0];rp[0]=d;len=l;st=4;}
  else{int w=0,one=0;if(x(r,&m->r0[st],which!=0)){w=1;if(x(r,&m->r1[st],which!=1)){w=2;if(x(r,&m->r2[st],which!=2))w=3;}}else one=!x(r,&m->one[st][ps],1);u32 d=rp[w];for(int k=w;k>0;k--)rp[k]=rp[k-1];rp[0]=d;len=one?1:lzlen(r,m,1,ps,len);st=one?6:5;}
  if(r->dec){if(rp[0]+1u>i||len>(int)(n-i))break;for(int k=0;k<len;k++)o[i+k]=o[i+k-rp[0]-1];}
  i+=len;}
 free(m);free(h);free(h2);free(c);}

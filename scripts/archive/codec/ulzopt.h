// Cheapest path through literals and copies, priced with the live model. Same stream as lz() reads.
static float PC[2049];static int pcready;
static inline float bc(const P2*p,int bit){u32 q=(p->a+p->b)>>5;if(q<8)q=8;if(q>2040)q=2040;return PC[bit?2048-q:q];}
static float tcost(const P2*p,int bits,int v){float c=0;int n=1;for(int b=bits-1;b>=0;b--){int k=v>>b&1;c+=bc(p+n,k);n=n*2+k;}return c;}
static float lencost(const LM*m,int k,int ps,int l){l-=2;if(l<8)return bc(&m->lc[k][0],0)+tcost(m->llow[k][ps],3,l);float c=bc(&m->lc[k][0],1);if(l<16)return c+bc(&m->lc[k][1],0)+tcost(m->lmid[k][ps],3,l-8);return c+bc(&m->lc[k][1],1)+tcost(m->lhigh[k],8,l-16);}
static float distcost(const LM*m,int l,u32 d,const float*slots,const float*al){int ls=l<5?l-2:3;if(d<4)return slots[ls*64+d];int b=31-__builtin_clz(d),s=b*2+(d>>(b-1)&1),fb=b-1;u32 base=(2|(s&1))<<fb;float c=slots[ls*64+s];
 if(fb<=4){int n=1;for(int i=0;i<fb;i++){int k=(d-base)>>i&1;c+=bc(&m->mid[s][n],k);n=n*2+k;}return c;}return c+(fb-4)+al[(d-base)&15];}
static float litcost(const LM*m,int mode,const u8*o,size_t i,int st,u32 rep0){int pv=i?o[i-1]:0;const P2*p=m->lit[mode][((mode?i&3:0)<<8)|(mode>1?pv>>5:pv)];int s=o[i],n=1;float c=0;
 if(st>=4&&i>=rep0+1){int mb=o[i-rep0-1],off=1;for(int b=7;b>=0;b--){int k=mb>>b&1,bit=s>>b&1;c+=bc(&p[off?0x100+(k<<8)+n:n],bit);n=n*2+bit;if(k!=bit)off=0;}}
 else for(int b=7;b>=0;b--){int bit=s>>b&1;c+=bc(&p[n],bit);n=n*2+bit;}return c;}
typedef struct{float c;int from,len;u32 d;int w;int st;u32 rp[4];}Nd; // w: -2 literal, -1 new distance, 0..3 repeat
#define WIN 4096
#define NICE 160
static void lzopt(Rc*r,u8*o,size_t n,const Rng*g,int depth){if(!pcready){for(int i=1;i<=2048;i++)PC[i]=-log2f(i/2048.f);PC[0]=20;pcready=1;}
 LM*m=malloc(sizeof*m);for(P2*p=(P2*)m;p<(P2*)(m+1);p++)p->a=p->b=16384;int*h=malloc(4<<22),*c=malloc(4*(n+8)),*h3=malloc(4<<16);memset(h,-1,4<<22);memset(h3,-1,4<<16);
 Nd*N=malloc(sizeof(Nd)*(WIN+LMAX+2));int*path=malloc(4*(WIN+LMAX+2));size_t i=0,ins=0;const Rng*q=g;int st=0;u32 rp[4]={0,1,2,3};static __thread float slots[256],al[16];
 while(i<n){int lim=MIN((size_t)WIN,n-i),end=lim,hard=0;for(int k=0;k<=lim+LMAX&&k<WIN+LMAX+2;k++)N[k].c=1e30f;N[0].c=0;N[0].st=st;memcpy(N[0].rp,rp,16);
  for(int l=0;l<4;l++)for(int s=0;s<64;s++)slots[l*64+s]=tcost(m->slot[l],6,s);for(int v=0;v<16;v++){int k=1;float a=0;for(int j=0;j<4;j++){int b=v>>j&1;a+=bc(&m->al[k],b);k=k*2+b;}al[v]=a;}
  static __thread float lcst[2][4][LMAX+1];for(int k=0;k<2;k++)for(int p=0;p<4;p++)for(int l=2;l<=LMAX;l++)lcst[k][p][l]=lencost(m,k,p,l);
  const Rng*qq=q;
  for(int k=0;k<lim;k++){size_t at=i+k;while(at>=qq->end)qq++;Nd*a=N+k;if(a->c>1e29f){continue;}int ps=at&3;size_t mx=MIN((size_t)LMAX,n-at);
   float lc=a->c+bc(&m->ism[a->st][ps],0)+litcost(m,qq->mode,o,at,a->st,a->rp[0]);if(lc<N[k+1].c){Nd*b=N+k+1;b->c=lc;b->from=k;b->len=1;b->w=-2;b->st=a->st<4?0:a->st-3;memcpy(b->rp,a->rp,16);}
   while(ins<=at){if(ins==at){if(ins+4<n)c[ins]=h[H4(ins)];break;}if(ins+4<n){u32 z=H4(ins);c[ins]=h[z];h[z]=ins;h3[H3(ins)]=ins;}ins++;}
   float mc=a->c+bc(&m->ism[a->st][ps],1),rc=mc+bc(&m->rep[a->st],1);
   if(at>=a->rp[0]+1u&&o[at]==o[at-a->rp[0]-1]){float t=rc+bc(&m->r0[a->st],0)+bc(&m->one[a->st][ps],0);if(t<N[k+1].c){Nd*b=N+k+1;b->c=t;b->from=k;b->len=1;b->w=0;b->st=6;memcpy(b->rp,a->rp,16);}}
   if(mx<2)continue;int longest=0;int lr=0,lrw=0;
   for(int w=0;w<4;w++){if(at<a->rp[w]+1u)continue;const u8*x_=o+at,*y=x_-a->rp[w]-1;size_t e=0;while(e<mx&&x_[e]==y[e])e++;if(e<2)continue;float z=rc+bc(&m->r0[a->st],w!=0)+(w?bc(&m->r1[a->st],w!=1)+(w>1?bc(&m->r2[a->st],w!=2):0):bc(&m->one[a->st][ps],1));
    if((int)e>lr)lr=e,lrw=w;for(int l=2;l<=(int)e;l++){float t=z+lcst[1][ps][l];if(t<N[k+l].c){Nd*b=N+k+l;b->c=t;b->from=k;b->len=l;b->w=w;b->d=a->rp[w];b->st=5;b->rp[0]=a->rp[w];for(int u=0,j=1;u<4;u++)if(u!=w)b->rp[j++]=a->rp[u];}}}
   (void)lrw;int bl=2;float nc=mc+bc(&m->rep[a->st],0);
   if(at+4<n){int z=h3[H3(at)];if(z>=0&&(size_t)z<at&&at-z<65536){size_t e=0;while(e<mx&&o[at+e]==o[z+e])e++;if(e>=3){u32 d=at-z-1;for(int l=3;l<=(int)e;l++){float t=nc+lcst[0][ps][l]+distcost(m,l,d,slots,al);if(t<N[k+l].c){Nd*b=N+k+l;b->c=t;b->from=k;b->len=l;b->w=-1;b->d=d;b->st=4;b->rp[0]=d;b->rp[1]=a->rp[0];b->rp[2]=a->rp[1];b->rp[3]=a->rp[2];}}bl=e;}}
    int t_=0;for(int z=h[H4(at)];z>=0&&t_<depth&&bl<(int)mx;z=c[z],t_++){if((size_t)z>=at)continue;/* seen while looking past an earlier cut */if(o[z+bl]!=o[at+bl])continue;size_t e=0;while(e<mx&&o[at+e]==o[z+e])e++;if((int)e>bl){u32 d=at-z-1;for(int l=MAX(3,bl>3?bl-1:3);l<=(int)e;l++){float t=nc+lcst[0][ps][l]+distcost(m,l,d,slots,al);if(t<N[k+l].c){Nd*b=N+k+l;b->c=t;b->from=k;b->len=l;b->w=-1;b->d=d;b->st=4;b->rp[0]=d;b->rp[1]=a->rp[0];b->rp[2]=a->rp[1];b->rp[3]=a->rp[2];}}bl=e;}}}
   longest=MAX(bl>2?bl:0,lr);
   if(longest>=NICE){end=k+longest;hard=1;break;}}
  if(!hard){end=lim;}
  int np=0;for(int k=end;k>0;k=N[k].from)path[np++]=k;
  // without a hard stop the tail is priced blind: keep the first part only
  int keep=hard||i+end>=n?0:end-end/8;
  while(np--){Nd*b=N+path[np];if(keep&&b->from>=keep)break;size_t at=i;while(at>=q->end)q++;int ps=at&3;
   x(r,&m->ism[st][ps],b->w!=-2);
   if(b->w==-2){literal(r,m,q->mode,o,at,st,rp[0]);st=st<4?0:st-3;i++;N[0].from=0;}
   else{x(r,&m->rep[st],b->w>=0);if(b->w<0){int l=lzlen(r,m,0,ps,b->len);lzdist(r,m,l,b->d);rp[3]=rp[2];rp[2]=rp[1];rp[1]=rp[0];rp[0]=b->d;st=4;}
    else{int w=b->w;x(r,&m->r0[st],w!=0);if(w){x(r,&m->r1[st],w!=1);if(w>1)x(r,&m->r2[st],w!=2);}else x(r,&m->one[st][ps],b->len>1);u32 d=rp[w];for(int k=w;k>0;k--)rp[k]=rp[k-1];rp[0]=d;if(b->len>1)lzlen(r,m,1,ps,b->len);st=b->len>1?5:6;}i+=b->len;}}
 }
 free(m);free(h);free(c);free(h3);free(N);free(path);}

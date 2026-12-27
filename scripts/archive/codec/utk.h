// UTK1 skeleton clips: rows of half-float 3x4 matrices (each row ends with its part of the place) by frame and bone, after a 256 byte head.
// Each bone is kept relative to the bone it follows best, as a turn (three of four quaternion parts) and a place, and only its changes are coded.
#define KQ 8192.
#define KP 512.
static double h2d(u16 h){int s=h>>15,e=h>>10&31,m=h&1023;double v=e==0?ldexp(m,-24):e==31?65504:ldexp(1024+m,e-25);return s?-v:v;}
static u16 d2h(double v){int s=v<0;v=fabs(v);if(v<ldexp(1,-25))return s<<15;if(v>=65504)return s<<15|0x7bff;int e;double f=frexp(v,&e);e+=14;if(e<=0){int m=(int)floor(ldexp(v,24)+.5);return s<<15|m;}int m=(int)floor(ldexp(f,11)+.5);if(m==2048){m=1024;e++;}if(e>30)return s<<15|0x7bff;return s<<15|e<<10|(m-1024);}
typedef struct{double r[9],p[3];}Kx;
static void kmul(const Kx*l,const Kx*q,Kx*o){for(int i=0;i<3;i++)for(int j=0;j<3;j++)o->r[i*3+j]=l->r[i*3]*q->r[j]+l->r[i*3+1]*q->r[3+j]+l->r[i*3+2]*q->r[6+j];for(int j=0;j<3;j++)o->p[j]=l->p[0]*q->r[j]+l->p[1]*q->r[3+j]+l->p[2]*q->r[6+j]+q->p[j];}
static void kinv(const Kx*w,const Kx*q,Kx*l){for(int i=0;i<3;i++)for(int j=0;j<3;j++)l->r[i*3+j]=w->r[i*3]*q->r[j*3]+w->r[i*3+1]*q->r[j*3+1]+w->r[i*3+2]*q->r[j*3+2];double d[3]={w->p[0]-q->p[0],w->p[1]-q->p[1],w->p[2]-q->p[2]};for(int j=0;j<3;j++)l->p[j]=d[0]*q->r[j*3]+d[1]*q->r[j*3+1]+d[2]*q->r[j*3+2];}
static void toq(const double*m,double*q){double t[4]={1+m[0]-m[4]-m[8],1-m[0]+m[4]-m[8],1-m[0]-m[4]+m[8],1+m[0]+m[4]+m[8]};int k=0;for(int i=1;i<4;i++)if(t[i]>t[k])k=i;double s=.5/sqrt(t[k]>1e-9?t[k]:1e-9);
 if(k==0){q[0]=t[0];q[1]=m[1]+m[3];q[2]=m[2]+m[6];q[3]=m[5]-m[7];}else if(k==1){q[0]=m[1]+m[3];q[1]=t[1];q[2]=m[5]+m[7];q[3]=m[6]-m[2];}else if(k==2){q[0]=m[2]+m[6];q[1]=m[5]+m[7];q[2]=t[2];q[3]=m[1]-m[3];}else{q[0]=m[5]-m[7];q[1]=m[6]-m[2];q[2]=m[1]-m[3];q[3]=t[3];}
 for(int i=0;i<4;i++)q[i]*=s;}
static void fromq(const double*q,double*m){double x=q[0],y=q[1],z=q[2],w=q[3];m[0]=1-2*(y*y+z*z);m[1]=2*(x*y+z*w);m[2]=2*(x*z-y*w);m[3]=2*(x*y-z*w);m[4]=1-2*(x*x+z*z);m[5]=2*(y*z+x*w);m[6]=2*(x*z+y*w);m[7]=2*(y*z-x*w);m[8]=1-2*(x*x+y*y);}
typedef struct{Num turn[4],place[4],first[2];P2 par[256],still[8],same[2][4][3],drop[4],dv[4];}KM;
static void kget(const u16*h,Kx*o){for(int i=0;i<3;i++){for(int j=0;j<3;j++)o->r[j*3+i]=h2d(h[i*4+j]);o->p[i]=h2d(h[i*4+3]);}for(int i=0;i<3;i++){double l=sqrt(o->r[i*3]*o->r[i*3]+o->r[i*3+1]*o->r[i*3+1]+o->r[i*3+2]*o->r[i*3+2]);if(l>1e-6)for(int j=0;j<3;j++)o->r[i*3+j]/=l;}}
// tq, tp: how far a kept value may be from the source before it is coded again
static void clips(Rc*r,u16*h,int F,int B,double tq,double tp){KM*M=malloc(sizeof*M);for(P2*p=(P2*)M;p<(P2*)(M+1);p++)p->a=p->b=16384,p->n=0;
 int*par=calloc(B,4);if(!r->dec){Kx*s=malloc(sizeof(Kx)*B*64);int n=0;for(int f=0;f<F&&n<64;f+=F>64?F/64:1,n++)for(int b=0;b<B;b++)kget(h+((size_t)f*B+b)*12,s+n*B+b);
  for(int b=0;b<B;b++){double best=1e30;for(int p=-1;p<b;p++){double c=0;Kx o,l;for(int i=0;i<n;i++){if(p<0)l=s[i*B+b];else kinv(s+i*B+b,s+i*B+p,&l);if(i){for(int j=0;j<9;j++)c+=fabs(l.r[j]-o.r[j])*8;for(int j=0;j<3;j++)c+=fabs(l.p[j]-o.p[j]);}o=l;}c+=n*.002;if(c<best){best=c;par[b]=p+1;}}}free(s);}
 for(int b=0;b<B;b++){int n=1;for(int i=7;i>=0;i--)n=n*2+x(r,&M->par[n],par[b]>>i&1);par[b]=n-256;if(par[b]>b)par[b]=0;}
 i32*v=calloc(B*6,4),*d=calloc(B*6,4);u8*drop=calloc(B,1),*st=calloc(B,1);Kx*W=malloc(sizeof(Kx)*B),*S=malloc(sizeof(Kx)*B);
 for(int f=0;f<F;f++)for(int b=0;b<B;b++){Kx l;double q[4]={0,0,0,1};if(!r->dec){kget(h+((size_t)f*B+b)*12,S+b);if(par[b])kinv(S+b,S+par[b]-1,&l);else l=S[b];toq(l.r,q);}
  i32*V=v+b*6;int still=f>0;int dr=drop[b];
  if(!r->dec){double a=q[dr];if(a<0)for(int i=0;i<4;i++)q[i]=-q[i];if(!f||fabs(a)<.45){still=0;dr=0;for(int i=1;i<4;i++)if(fabs(q[i])>fabs(q[dr]))dr=i;if(q[dr]<0)for(int i=0;i<4;i++)q[i]=-q[i];}
   if(still){for(int i=0,k=0;i<4;i++)if(i!=dr)still&=fabs(V[k++]/KQ-q[i])<=tq;for(int i=0;i<3;i++)still&=fabs(V[3+i]/KP-l.p[i])<=tp;}}
  if(f)still=!x(r,&M->still[st[b]&7],!still);st[b]=st[b]<<1|still;
  if(!still){int ch=x(r,&M->drop[f==0],dr!=drop[b]);if(ch){dr=x(r,&M->dv[1],dr>>1)<<1|0;int lo=r->dec?0:0;(void)lo;}
   if(ch){int want=0;if(!r->dec){/* low bit from the encoder's choice */want=0;}(void)want;}
   KIND=1;static __thread int low;if(ch){int bit=0;if(!r->dec){int best=0;for(int i=1;i<4;i++)if(fabs(q[i])>fabs(q[best]))best=i;bit=best&1;}low=x(r,&M->dv[2+(dr>>1)],bit);dr=(dr&2)|low;drop[b]=dr;for(int i=0;i<6;i++)d[b*6+i]=0;}
   for(int g=0,k=0;g<2;g++)for(int i=0;i<(g?3:4);i++){if(!g&&i==dr)continue;double z=r->dec?0:g?l.p[i]*KP:q[i]*KQ;int c=f==0?0:MIN(3,abs(d[b*6+k])>8?3:abs(d[b*6+k])>1?2:d[b*6+k]!=0);
    int pr=(ch&&!g)||!f?0:V[k];int e=pr+(f&&!ch?d[b*6+k]:0);/* hold, or go on at the same pace */
    i32 nw;int keep=!r->dec&&fabs(pr-z)<=(g?tp*KP:tq*KQ)&&f;if(f&&!x(r,&M->same[g][c][i%3],!keep))nw=pr;else{i32 t=r->dec?0:(i32)floor(z+.5);nw=e+num(r,f?(g?&M->place[c]:&M->turn[c]):&M->first[g],0,t-e);}
    d[b*6+k]=f&&!(ch&&!g)?nw-pr:0;V[k++]=nw;}}
  else for(int i=0;i<6;i++)d[b*6+i]=0;
  if(r->dec){double s=1;Kx o;for(int i=0,k=0;i<4;i++)if(i!=drop[b]){q[i]=V[k++]/KQ;s-=q[i]*q[i];}q[drop[b]]=sqrt(s>0?s:0);fromq(q,o.r);for(int i=0;i<3;i++)o.p[i]=V[3+i]/KP;if(par[b])kmul(&o,W+par[b]-1,W+b);else W[b]=o;u16*t=h+((size_t)f*B+b)*12;for(int i=0;i<3;i++){for(int j=0;j<3;j++)t[i*4+j]=d2h(W[b].r[j*3+i]);t[i*4+3]=d2h(W[b].p[i]);}}}
 free(M);free(par);free(v);free(d);free(drop);free(st);free(W);free(S);}
